"""One isolated controller per registered service. No simulated evidence."""

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import supply
from approval import InvalidRequest, Review, fingerprint, intent, utc
from http_api import GitLab, check, load_json
from journal import Journal


def pin(record):
    return {k: record[k] for k in ("revision", "snapshot")}


class Controller:
    def __init__(self, c, journal, delivery, app, review):
        self.c = c
        self.j = journal
        self.d = delivery
        self.app = app
        self.review = review
        self.prefix = c["service"] + "-"

    def candidate(self, meta):
        return self.prefix + "ci-" + str(meta["pipeline"])

    def qualify(self, meta):
        self.j.guard()
        check(
            0 <= time.time() - meta["checked"] <= self.c["max_age_seconds"],
            "expired candidate",
        )
        origin = supply.source(self.c, self.app, meta["pipeline"])
        check(
            all(meta[key] == value for key, value in origin.items()), "pipeline changed"
        )
        supply.sonar(self.c, meta["analysis"], meta["sha"])
        supply.verify_controls(self.c, meta)
        return supply.verify(self.c, meta)

    def stage(self, meta):
        rid = self.candidate(meta)
        phase, saved = self.j.get(rid)
        if phase == "tested":
            check(
                saved["policy"] == fingerprint(self.c)
                and all(
                    saved["meta"][k] == meta[k]
                    for k in ("project", "pipeline", "jobs", "sha", "archive", "digest")
                ),
                "tested candidate changed, run a new pipeline",
            )
            return
        check(phase == "new", "STG already attempted, reconcile first")

        def guard():
            self.qualify(meta)
            branch = self.app("/repository/branches/main")
            check(
                branch["protected"] and branch["commit"]["id"] == meta["sha"],
                "STG superseded",
            )

        guard()
        previous = self.d.pointer("stg")
        record = self.d.prepare("stg", meta["digest"])
        check(
            record["image"] == supply.repository(self.c) + "@" + meta["digest"],
            "STG image",
        )
        data = {"meta": meta, "record": record, "policy": fingerprint(self.c)}
        self.j.put(rid, "staging", data)
        if previous != pin(record):
            self.d.push(record, previous, guard)
        self.d.observe(record, meta["sha"])
        guard()
        record["verified_at"] = int(time.time())
        self.j.put(rid, "tested", data)

    def live_request(self, request):
        check(
            intent(self.c, self.app, request["iid"]) == request,
            "issue changed or closed",
        )

    def propose(self, rid, iid):
        request = intent(self.c, self.app, iid)
        if time.time() > utc(request["last_start"]):
            raise InvalidRequest("late request")
        phase, candidate = self.j.get(self.prefix + "ci-" + str(request["pipeline"]))
        if phase != "tested" or candidate["policy"] != fingerprint(self.c):
            raise InvalidRequest("STG not verified, resubmit after verification")
        meta = candidate["meta"]
        image = self.qualify(meta)
        check(
            utc(request["last_start"]) <= meta["checked"] + self.c["max_age_seconds"],
            "evidence expires",
        )
        previous = self.d.pointer("prd")
        baseline = self.d.baseline(previous)
        record = self.d.prepare("prd", meta["digest"])
        check(
            image == record["image"] == candidate["record"]["image"],
            "A mode requires identical digest",
        )
        check(previous != pin(record), "already deployed")
        plan = {
            "id": rid,
            "policy": fingerprint(self.c),
            "request": request,
            "evidence": meta,
            "tested": candidate["record"],
            "security": supply.release_controls(self.c, meta, candidate["record"]),
            "baseline": baseline,
            "target": record,
            "rendered": self.d.manifest(record).decode().splitlines(),
            "observe_seconds": self.c["observe_seconds"],
            "notice": "Isolated lab. Approval authorizes scheduled execution. No SQL or migrations.",
        }

        supply.evidence_window(
            self.c, meta, plan["security"], utc(request["last_start"])
        )

        def ready():
            self.live_request(request)
            self.j.guard()
            check(time.time() <= utc(request["last_start"]), "late request")

        ready()
        self.j.put(rid, "preparing", {"plan": plan})
        self.d.push(record, previous, ready, bind=False)
        ready()
        ref = self.review.open(plan)
        self.j.put(rid, "approval", {"plan": plan, "mr": ref})

    def execute(self, rid, data):
        plan, ref = data["plan"], data["mr"]
        request = plan["request"]
        meta = plan["evidence"]
        record = plan["target"]
        previous = pin(plan["baseline"]) if plan["baseline"] else None
        check(plan["policy"] == fingerprint(self.c), "policy changed")
        check(
            rid == plan["id"] == self.prefix + "issue-" + str(request["iid"])
            and meta["project"] == self.c["source_id"]
            and request["pipeline"] == meta["pipeline"]
            and record["image"] == plan["tested"]["image"]
            and self.j.get(self.candidate(meta))
            == (
                "tested",
                dict(meta=meta, record=plan["tested"], policy=plan["policy"]),
            ),
            "tested evidence changed",
        )
        self.live_request(request)
        check(time.time() <= utc(request["last_start"]), "expired")
        pm = self.review.approved(ref, plan)
        if pm is None or time.time() < utc(request["start"]):
            return
        data["pm"] = pm

        def guard(merged=True):
            check(self.qualify(meta) == record["image"], "digest mismatch")
            check(self.review.approved(ref, plan, merged) == pm, "approval changed")
            check(
                supply.release_controls(self.c, meta, plan["tested"])
                == plan["security"],
                "security evidence changed",
            )
            self.live_request(request)
            self.j.guard()
            check(
                utc(request["start"]) <= time.time() <= utc(request["last_start"]),
                "outside release window",
            )

        def baseline():
            check(self.d.pointer("prd") == previous, "desired baseline drift")
            check(self.d.baseline(previous) == plan["baseline"], "live baseline drift")

        baseline()
        self.d.manifest(record)
        self.d.admission_ready()
        guard(False)
        self.j.put(rid, "merging", data)
        self.review.merge(ref)
        baseline()
        self.d.admission_ready()
        self.j.put(rid, "writing", data)
        self.d.push(record, previous, guard)
        self.j.put(rid, "syncing", data)

        def authorize():
            self.d.admission_ready()
            guard()
            check("admit_from" not in data, "duplicate synchronization")
            data["admit_from"] = int(time.time())
            self.j.put(rid, "syncing", data)

        with self.j.admission():
            self.d.sync(record, authorize)
            check("admit_from" in data, "missing admission lease")
            self.j.put(rid, "observing", data)
            self.d.observe(record, meta["sha"])
            self.d.admission_ready()
            self.j.guard()
        self.j.put(rid, "completed", data)

    def reconcile(self, iid):
        # Read-only for external systems. No merge, sync, retry or rollback here.
        check(type(iid) is int and iid > 0, "issue")
        rid = self.prefix + "issue-" + str(iid)
        phase, data = self.j.get(rid)
        check(phase in ("syncing", "observing"), "not an uncertain sync")
        plan = data["plan"]
        check(
            "admit_from" in data
            and plan["id"] == rid
            and plan["policy"] == fingerprint(self.c)
            and data["mr"]["plan"] == fingerprint(plan),
            "no authorized sync or changed plan",
        )
        record = plan["target"]
        check(self.d.pointer("prd") == pin(record), "target drift")
        self.d.manifest(record)
        check(
            supply.verify(self.c, plan["evidence"]) == record["image"], "registry drift"
        )
        self.d.admission_ready()
        self.d.observe(record, plan["evidence"]["sha"])
        self.d.unchanged()
        data["reconciled_from"] = phase
        self.j.put(rid, "completed", data)

    def tick(self):
        self.j.guard()
        # A previous operation with an uncertain result blocks all new PRD actions.
        pending = self.j.db.execute(
            "SELECT id,phase FROM releases WHERE id GLOB ? AND phase NOT IN "
            "('completed','cancelled','rejected') ORDER BY rowid LIMIT 1",
            (self.prefix + "issue-*",),
        ).fetchone()
        if pending:
            rid, phase = pending
            check(phase == "approval", "in-flight release requires reconciliation")
            _, data = self.j.get(rid)
            request = data["plan"]["request"]
            raw = self.app("/issues/" + str(request["iid"]))
            if raw["state"] == "closed" or time.time() > utc(request["last_start"]):
                self.j.put(rid, "cancelled", data)
                return
            self.execute(rid, data)
            return
        # Closed, malformed or already completed tickets must not indefinitely
        # hide newer submissions. Bound the polling cost per controller tick.
        for page in range(1, 21):
            issues = self.app(
                "/issues?scope=all&state=opened&labels=release&order_by=created_at"
                f"&sort=asc&per_page=100&page={page}"
            )
            for item in issues:
                if item["author"]["id"] not in self.c["supplier_ids"]:
                    continue
                rid = self.prefix + "issue-" + str(item["iid"])
                if self.j.get(rid)[0] == "new":
                    try:
                        self.propose(rid, item["iid"])
                    except InvalidRequest:
                        # Never discard an operation that might already have
                        # written a remote snapshot or opened a review.
                        if self.j.get(rid)[0] == "new":
                            self.j.put(rid, "rejected", {"issue": item["iid"]})
                        raise
                    return
            if len(issues) < 100:
                return
        raise ValueError("too many open requests, review and close old issues")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=("collect", "publish", "sign", "stage", "tick", "notify", "reconcile"),
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--tools", type=Path)
    parser.add_argument("--issue", type=int)
    args = parser.parse_args()
    c = load_json(args.config.read_text())
    supply.validate_config(c)
    # Runner registration and identity are scoped to one protected control project.
    # Read-only local reconciliation is the sole entry point outside GitLab CI.
    if args.action != "reconcile":
        check(
            os.environ.get("CI_PROJECT_ID") == str(c["control_id"])
            and os.environ.get("CI_SERVER_URL") == c["gitlab"]
            and os.environ.get("CI_COMMIT_BRANCH") == "main"
            and os.environ.get("CI_COMMIT_REF_PROTECTED") == "true"
            and os.environ.get("CI_PIPELINE_SOURCE") in ("schedule", "web"),
            "untrusted control project or ref",
        )
    os.umask(0o077)
    if args.action == "collect":
        supply.collect(c, Path.cwd() / "quarantine")
        return
    if args.action == "publish":
        meta = supply.publish(c, Path.cwd() / "quarantine")
        with Path("uploaded.json").open("x") as f:
            json.dump(meta, f)
        return
    if args.action == "sign":
        meta = supply.sign(
            c,
            load_json(Path("receipt.json").read_text()),
            load_json(Path("uploaded.json").read_text()),
        )
        with Path("signed.json").open("x") as f:
            json.dump(meta, f)
        return
    journal = Journal(args.state, c)
    try:
        if args.action == "notify":
            journal.flush()
            return
        sys.path.insert(0, str(args.tools.resolve()))
        from delivery import Delivery

        check(c["gitops"].startswith(c["gitlab"] + "/"), "GitOps origin")
        with tempfile.TemporaryDirectory() as work:
            app = GitLab(c["gitlab"], c["source_id"], "SOURCE_READ")
            gitops = Delivery(c, work)
            review = (
                Review(c, GitLab(c["gitlab"], c["requests_id"], "REQUESTS_BOT"))
                if args.action == "tick"
                else None
            )
            controller = Controller(c, journal, gitops, app, review)
            if args.action == "stage":
                controller.stage(load_json(Path("signed.json").read_text()))
            elif args.action == "reconcile":
                controller.reconcile(args.issue)
            else:
                controller.tick()
    finally:
        journal.close()


if __name__ == "__main__":
    main()
