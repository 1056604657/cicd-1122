"""Exercise both repositories with fake identities, time, reports and digests."""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from gate import approve, authorize, recovery, require

HERE = Path(__file__).resolve().parent
POLICY = json.loads((HERE.parent / "policies/project-a.json").read_text())


def sample(name, record, baseline):
    return {
        "id": "REL-0042",
        "run": "candidate-42",
        "project": "project-a",
        "requester": "vendor-a",
        "service": name,
        "cluster": "cluster-a-prd",
        "namespace": "project-a-prd",
        "type": "Normal Release",
        "mode": "A",
        "reason": "Add delivery note",
        "impact": "rolling",
        "source": "b" * 40,
        "image": record["image"],
        "tested_image": record["image"],
        "revision": record["revision"],
        "snapshot": record["snapshot"],
        "baseline": baseline,
        "start": 10,
        "last_start": 20,
        "recover_until": 30,
        "expires": 25,
        "checks": {key: "pass" for key in POLICY["required"]},
        "sql": None,
    }


def current(plan):
    return {
        "frozen": False,
        "revoked": False,
        "locked": True,
        "phase": "pending",
        "live": plan["baseline"],
        "desired": plan["baseline"],
        "receipt": None,
        "registry_image": plan["image"],
        "render": plan["snapshot"],
    }


def demo(source, service, special, failure, sql):
    sys.path.insert(0, str(source / "tools"))
    from target import activate, git, prepare

    with tempfile.TemporaryDirectory() as work:
        root = Path(work).resolve()
        for folder in ("components", "projects"):
            shutil.copytree(
                source / folder,
                root / folder,
                ignore=shutil.ignore_patterns("snapshots", "target.yaml"),
            )
        git(root, "init", "-q", "-b", "main")
        git(root, "config", "user.name", "Local rehearsal")
        git(root, "config", "user.email", "lab@example.invalid")
        git(root, "config", "commit.gpgSign", "false")
        git(root, "add", ".")
        git(root, "commit", "-qm", "test fixtures")
        old = prepare(root, service, "prd", "sha256:" + "a" * 64)
        previous = activate(root, old, None)
        stg = prepare(root, service, "stg", "sha256:" + "b" * 64)
        activate(root, stg, None)
        record = prepare(root, service, "prd", stg["image"].split("@")[1])
        plan = sample(service, record, previous["snapshot"])
        plan["tested_image"] = stg["image"]
        if special:
            plan.update(type="Special Release", urgency="service outage")
        if sql:
            plan["sql"] = {
                "reviewer": "dba-a",
                "rehearsed": True,
                "database": "orders",
                "sha256": "c" * 64,
            }
        approval = approve(plan, POLICY, "pm-a", 9)
        state = current(plan)
        if sql:
            require(
                authorize(plan, POLICY, approval, state, 10) == "WAIT_DBA", "SQL order"
            )
            state["receipt"] = {
                "by": "dba-a",
                "at": 11,
                "release": plan["id"],
                "status": "done",
                "database": "orders",
                "sha256": plan["sql"]["sha256"],
            }
        require(
            authorize(plan, POLICY, approval, state, 12) == "SYNC_PINNED_TARGET",
            "blocked",
        )
        active = activate(root, record, previous)
        outcome = "simulated healthy"
        if failure:
            state.update(
                phase="failed",
                compatible=True,
                recovery_revoked=False,
                desired=active["snapshot"],
                verified_good=old["snapshot"],
            )
            require(
                recovery(plan, POLICY, approval, state, 22) == old["snapshot"],
                "bad recovery",
            )
            activate(root, old, active)
            outcome = "simulated recovery"
        print(
            json.dumps(
                {
                    "demo": True,
                    "type": plan["type"],
                    "approval": approval,
                    "service": service,
                    "outcome": outcome,
                },
                indent=2,
            )
        )
        print(git(root, "log", "--reverse", "--oneline"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("gitops", type=Path)
    parser.add_argument("--service", default="java-api", choices=POLICY["services"])
    parser.add_argument("--special", action="store_true")
    parser.add_argument("--failure", action="store_true")
    parser.add_argument("--sql", action="store_true")
    args = parser.parse_args()
    demo(args.gitops.resolve(), args.service, args.special, args.failure, args.sql)
