"""Controlled restoration of the immediately preceding verified PRD snapshot.

A rollback has its own human approval, release window and scan. Old approvals,
failed-release lease times and vendor Issue contents never authorize writes.
"""

import datetime
import os
import re
import tempfile
import time
from pathlib import Path

import supply
from approval import fingerprint, member, utc
from http_api import GitLab, check, load_json

ELIGIBLE = ("completed", "syncing", "observing")
WINDOW = 3600


def stamp(value):
    return datetime.datetime.fromtimestamp(value, datetime.UTC).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def inputs():
    issue = os.environ["ROLLBACK_ISSUE"]
    ticket = os.environ["ROLLBACK_TICKET"]
    pipeline = os.environ["CI_PIPELINE_ID"]
    check(
        os.environ["CI_PIPELINE_SOURCE"] == "web"
        and re.fullmatch("[1-9][0-9]{0,14}", issue)
        and re.fullmatch("[A-Z][A-Z0-9]{1,15}-[1-9][0-9]{0,14}", ticket)
        and re.fullmatch("[1-9][0-9]{0,17}", pipeline),
        "manual rollback requires original issue and change reference",
    )
    return int(issue), ticket, int(pipeline)


def operator(c, pipeline):
    """Verify the web initiator with GitLab, not a user-selected actor ID."""
    api = GitLab(c["gitlab"], c["control_id"], "CONTROL_READ")
    run = api(f"/pipelines/{pipeline}")
    user = run["user"]["id"]
    branch = api("/repository/branches/main")
    check(
        run["id"] == pipeline
        and run["project_id"] == c["control_id"]
        and run["source"] == "web"
        and run["ref"] == "main"
        and branch["protected"] is True
        and run["sha"] == branch["commit"]["id"] == os.environ["CI_COMMIT_SHA"]
        and user not in c["supplier_ids"] + [c["bot_id"]]
        and str(user) == os.environ["GITLAB_USER_ID"],
        "invalid rollback initiator or stale control revision",
    )
    member(api, user, minimum=40)
    return user


def images_match(c, plan, verified):
    meta = plan["evidence"]
    target = supply.production(c, meta)
    check(
        verified
        == plan["tested"]["image"]
        == supply.repository(c) + "@" + meta["digest"]
        and plan["target"]["image"] == supply.repository(c) + "@" + target["digest"],
        "unsigned or replaced image",
    )


def scan(c, source):
    """Runs only on the isolated quarantine runner with read-only CCR access."""
    issue, ticket, pipeline = inputs()
    image = source["image"]
    check(
        source["issue"] == issue
        and source["ticket"] == ticket
        and source["pipeline"] == pipeline
        and source["policy"] == fingerprint(c)
        and re.fullmatch(
            re.escape(supply.repository(c)) + "@sha256:[a-f0-9]{64}", image
        ),
        "invalid rollback scan input",
    )
    with tempfile.TemporaryDirectory() as work:
        archive = Path(work) / "baseline.tar"
        supply.run("crane", "pull", image, str(archive), timeout=600)
        check(
            supply.run("crane", "digest", "--tarball", str(archive))
            == image.split("@")[1],
            "rollback archive digest",
        )
        db_updated = supply.rescan(c, archive)
    return dict(source=source, db_updated=db_updated, checked=int(time.time()))


def deadline(c, scan_record, candidate, release):
    # Do not open a longer window than any of the independent security controls.
    policy = c["security"]
    end = min(
        scan_record["checked"] + min(WINDOW, c["max_age_seconds"]),
        scan_record["db_updated"] + policy["db_max_age_seconds"],
    )
    limits = {t["name"]: t["max_age_seconds"] for t in policy["tasks"]}
    for reports in [candidate, *(release.values() if "legacy" in c else [release])]:
        for name, item in reports.items():
            end = min(
                end, item["expires_at"] - 1, item["finished_at"] + limits[name] - 1
            )
    return end


def proof(c, data, plan):
    """Shared by the writer and webhook. No substitution from the failed plan."""
    request = plan["request"]
    original = data["plan"]
    meta = plan["evidence"]
    scan_record = plan["scan"]
    start = utc(request["start"])
    end = utc(request["last_start"])
    check(
        request["scope"] == "application-rollback"
        and request["kind"] == "Rollback"
        and request["iid"] == original["request"]["iid"]
        and plan["id"]
        == f"{c['service']}-rollback-{request['iid']}-{request['control_pipeline']}"
        and original["id"] == f"{c['service']}-issue-{request['iid']}"
        and plan["failed_plan"] == data["mr"]["plan"] == fingerprint(original)
        and plan["failed_target"] == original["target"]
        and plan["pointer_commit"] == data["pointer_commit"]
        and plan["target"] == original["baseline"]
        and plan["target"]["snapshot"] != original["target"]["snapshot"]
        and plan["policy"] == original["policy"] == meta["policy"] == fingerprint(c)
        and request["pipeline"] == meta["pipeline"]
        and meta["project"] == c["source_id"]
        and scan_record["source"]
        == source_for(data, request["ticket"], request["control_pipeline"])
        and start == scan_record["checked"]
        and end
        == deadline(c, scan_record, plan["candidate_security"], plan["security"])
        and start <= time.time() <= end,
        "rollback binding or approval window invalid",
    )
    supply.check_db_age(c, scan_record["db_updated"])
    check(
        supply.assess(c, meta) == plan["candidate_security"]
        and supply.release_controls(c, meta, plan["tested"]) == plan["security"],
        "rollback assessment changed",
    )
    images_match(c, plan, supply.verify(c, meta))


def source_for(data, ticket, pipeline):
    plan = data["plan"]
    return dict(
        issue=plan["request"]["iid"],
        ticket=ticket,
        pipeline=pipeline,
        policy=plan["policy"],
        image=plan["baseline"]["image"],
        failed_plan=fingerprint(plan),
        pointer_commit=data["pointer_commit"],
    )


class Recovery:
    def __init__(self, controller, issue, ticket, pipeline, actor):
        self.w = controller
        self.c = controller.c
        self.j = controller.j
        self.d = controller.d
        self.review = controller.review
        self.issue = issue
        self.rid = controller.prefix + "issue-" + str(issue)
        self.ticket = ticket
        self.pipeline = pipeline
        self.actor = actor

    def current(self, allowed):
        phase, data = self.j.get(self.rid)
        check(phase in allowed, "not eligible for rollback")
        other = self.j.db.execute(
            "SELECT id FROM releases WHERE id GLOB ? AND id<>? AND phase NOT IN "
            "('completed','cancelled','rejected','rolled_back') LIMIT 1",
            (self.w.prefix + "issue-*", self.rid),
        ).fetchone()
        check(not other, "resolve other in-flight request first")
        plan = data["plan"]
        check(
            plan["id"] == self.rid
            and plan["policy"] == fingerprint(self.c)
            and plan["baseline"]
            and data.get("pointer_commit")
            and data["mr"]["plan"] == fingerprint(plan),
            "no approved prior baseline or changed policy",
        )
        self.d.admission_ready()
        self.d.rollback_ready(plan["target"], plan["baseline"], data["pointer_commit"])
        return phase, data

    def locate(self):
        _, data = self.current(ELIGIBLE)
        self.previous(data)
        return source_for(data, self.ticket, self.pipeline)

    def previous(self, data):
        # Only completed records from this service can establish a known version.
        baseline = data["plan"]["baseline"]
        rows = self.j.db.execute(
            "SELECT id,document FROM releases WHERE id GLOB ? AND phase='completed' ORDER BY rowid DESC",
            (self.w.prefix + "issue-*",),
        )
        for rid, raw in rows:
            old = load_json(raw)
            plan = old["plan"]
            if plan["target"] != baseline or plan["policy"] != fingerprint(self.c):
                continue
            check(
                rid == plan["id"]
                and old["mr"]["plan"] == fingerprint(plan)
                and self.j.get(self.w.candidate(plan["evidence"]))
                == (
                    "tested",
                    dict(
                        meta=plan["evidence"],
                        record=plan["tested"],
                        policy=plan["policy"],
                    ),
                )
                and self.d.manifest(baseline).decode().splitlines() == plan["rendered"],
                "invalid historical deployment",
            )
            self.review.file_matches(old["mr"], plan, "main")
            self.review.file_matches(data["mr"], data["plan"], "main")
            return plan
        raise ValueError("no verified previous production release under current policy")

    def request(self, scan_record):
        phase, data = self.current(ELIGIBLE)
        old = self.previous(data)
        start = scan_record["checked"]
        meta = old["evidence"]
        candidate = supply.assess(self.c, meta)
        release = supply.release_controls(self.c, meta, old["tested"])
        end = deadline(self.c, scan_record, candidate, release)
        plan = dict(
            id=f"{self.c['service']}-rollback-{self.issue}-{self.pipeline}",
            policy=fingerprint(self.c),
            pointer_commit=data["pointer_commit"],
            failed_plan=data["mr"]["plan"],
            failed_target=data["plan"]["target"],
            previous_release=old["id"],
            previous_plan=fingerprint(old),
            request=dict(
                scope="application-rollback",
                kind="Rollback",
                iid=self.issue,
                ticket=self.ticket,
                author=self.actor,
                control_pipeline=self.pipeline,
                pipeline=meta["pipeline"],
                start=stamp(start),
                last_start=stamp(end),
            ),
            evidence=meta,
            tested=old["tested"],
            target=old["target"],
            rendered=old["rendered"],
            scan=scan_record,
            candidate_security=candidate,
            security=release,
            notice="Rollback only. Approval confirms compatibility with live data and dependencies. No SQL.",
        )
        proof(self.c, data, plan)
        ref = self.review.open(plan)
        data["rollback"] = dict(plan=plan, mr=ref, from_phase=phase)
        self.j.put(self.rid, "rollback_approval", data)
        print(
            "Rollback approval MR", ref["iid"], "expires", plan["request"]["last_start"]
        )

    def execute(self, mr_iid):
        phase, data = self.j.get(self.rid)
        check(phase == "rollback_approval", "no pending rollback")
        rb = data["rollback"]
        plan, ref = rb["plan"], rb["mr"]
        check(
            plan["request"]["ticket"] == self.ticket
            and plan["request"]["iid"] == self.issue
            and plan["request"]["control_pipeline"] < self.pipeline
            and type(mr_iid) is int
            and ref["iid"] == mr_iid
            and plan["id"] == ref["branch"].removeprefix("release/")
            and fingerprint(plan) == ref["plan"]
            and rb["from_phase"] in ELIGIBLE,
            "wrong rollback request",
        )
        mr = self.review.api(f"/merge_requests/{ref['iid']}")
        if mr["state"] == "closed" or (
            mr["state"] == "opened" and time.time() > utc(plan["request"]["last_start"])
        ):
            del data["rollback"]
            self.j.put(self.rid, rb["from_phase"], data)
            print("Rollback cancelled before merge. Original phase restored.")
            return
        self.j.guard()
        self.current(("rollback_approval",))
        pm = self.review.approved(ref, plan)
        check(pm is not None, "rollback requires PM approval")
        rb.update(pm=pm, executor=self.actor, execution_pipeline=self.pipeline)
        check(
            fingerprint(self.previous(data)) == plan["previous_plan"],
            "previous plan changed",
        )

        def guard(merged=True):
            self.j.guard()
            self.d.admission_ready()
            check(
                self.review.approved(ref, plan, merged) == pm,
                "rollback approval changed",
            )
            proof(self.c, data, plan)
            self.j.guard()
            check(time.time() <= utc(plan["request"]["last_start"]), "rollback expired")

        guard(False)
        self.j.put(self.rid, "rollback_merging", data)
        self.review.merge(ref)
        self.j.put(self.rid, "rollback_writing", data)
        self.d.rollback(
            plan["failed_target"], plan["target"], plan["pointer_commit"], guard
        )
        rb["pointer_commit"] = self.d.head
        self.w.synchronize(self.rid, data, guard, rollback=True)
