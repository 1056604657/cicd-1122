"""Offline contract tests. Real Git clones, snapshots and pushes, fake external responses."""

import base64
import datetime
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(sys.argv.pop(1)).resolve()
BRIDGE = ROOT / "release-management" / "bridge"
sys.path[:0] = [str(BRIDGE), str(TOOLS / "tools")]
import approval
import controller
import supply
from delivery import Delivery
from journal import Journal
from target import git


def stamp(offset):
    return datetime.datetime.fromtimestamp(time.time() + offset, datetime.UTC).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


class Fake:
    def __init__(self):
        self.sha = "a" * 40
        self.author = 301
        self.form = json.loads((BRIDGE / "request.example.json").read_text())
        self.form.update(start=stamp(-60), last_start=stamp(1200))
        self.state = "opened"
        self.merged = False
        self.voter = None
        self.mrsha = "c" * 40
        self.issue = 7
        self.failed = None
        self.base = "b" * 40
        self.since = "v1"
        self.tasks = [
            dict(
                name=name,
                id=i + 1,
                status="success",
                allow_failure=False,
                pipeline={"id": 912},
                commit={"id": self.sha},
                runner={"id": 202 if name == "quality" else 201},
            )
            for i, name in enumerate(sorted(supply.REQUIRED))
        ]

    def __call__(self, path, method="GET", body=None, **kwargs):
        if path == "":
            return dict(
                id=101,
                ci_config_path="go-api.yml@delivery-lab/platform/ci-templates:lab-v0.10",
            )
        if path == "/pipelines/912":
            return dict(
                project_id=101,
                id=912,
                ref="main",
                sha=self.sha,
                status="success",
                source="push",
            )
        if path.startswith("/pipelines/912/jobs"):
            return self.tasks
        if path == "/repository/branches/main":
            return dict(protected=True, commit={"id": self.sha})
        if path.startswith("/members/all/"):
            return dict(id=int(path.split("/")[-1]), state="active", access_level=30)
        if path.startswith("/issues"):
            issue = dict(
                project_id=101,
                iid=self.issue,
                description=json.dumps(self.form),
                author={"id": self.author},
                state=self.state,
                labels=["release"],
                updated_at=self.since,
            )
            return ([issue] if self.state == "opened" else []) if "?" in path else issue
        raise AssertionError(path)

    def requests(self, path, method="GET", body=None):
        if path == "/repository/branches/main":
            return dict(protected=True, commit={"id": self.base})
        if path == "/repository/commits":
            (self.action,) = body["actions"]
            self.branch = body["branch"]
            return dict(parent_ids=[self.base], id=self.mrsha)
        if path == "/merge_requests":
            return {"iid": 88}
        if path == "/merge_requests/88":
            return dict(
                state="merged" if self.merged else "opened",
                author={"id": 103},
                sha=self.mrsha,
                source_project_id=102,
                target_project_id=102,
                source_branch=self.branch,
                head_pipeline={"sha": self.mrsha, "status": "success"},
                target_branch="main",
                merge_user={"id": 103},
            )
        if path.endswith("/versions"):
            return [dict(head_commit_sha=self.mrsha, base_commit_sha=self.base)]
        if path.endswith("/diffs"):
            return [dict(new_file=True, new_path=self.action["file_path"])]
        if path.endswith("/approval_state"):
            return dict(
                approval_rules_overwritten=False,
                rules=[
                    dict(
                        name="project-a-production",
                        approvals_required=1,
                        approved=bool(self.voter),
                        approved_by=[{"id": self.voter}],
                    )
                ],
            )
        if path.endswith("/merge"):
            if method != "PUT" or body["sha"] != self.mrsha or self.merged:
                raise AssertionError("incorrect merge")
            self.merged = True
            return dict(state="merged", sha=self.mrsha)
        if path.startswith("/repository/files/"):
            return dict(
                content=base64.b64encode(self.action["content"].encode()).decode()
            )
        return self(path, method, body)


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        src = self.root / "source"
        for folder in ("components", "projects"):
            shutil.copytree(
                TOOLS / folder,
                src / folder,
                ignore=shutil.ignore_patterns("snapshots", "target.yaml"),
            )
        git(src, "init", "-q", "-b", "main")
        git(src, "config", "user.name", "test")
        git(src, "config", "user.email", "pilot@example.invalid")
        git(src, "add", ".")
        git(src, "commit", "-qm", "inputs")
        self.remote = self.root / "remote.git"
        git(src, "clone", "--bare", "-q", str(src), str(self.remote))
        self.c = json.loads((BRIDGE / "config.example.json").read_text())
        self.c["gitops"] = str(self.remote)
        self.fake = Fake()
        self.pm = approval.Review(self.c, self.fake.requests)
        self.j = Journal(self.root, self.c)
        self.addCleanup(self.j.close)
        self.syncs = 0
        self.meta = dict(
            supply.source(self.c, self.fake, 912),
            checked=int(time.time()),
            analysis="ce12",
            digest="sha256:" + "a" * 64,
            archive="f" * 64,
        )
        self.issue = "go-api-issue-7"
        self.sig = True
        self.fail_sync = False
        self.enterContext(patch.object(supply, "sonar", lambda *a: None))
        self.enterContext(patch.object(supply, "verify", self.verify))
        self.tick(stage=True)

    def verify(self, c, meta):
        if not self.sig:
            raise ValueError("revoked")
        return supply.repository(c) + "@" + meta["digest"]

    def tick(self, stage=False, reconcile=False):
        with tempfile.TemporaryDirectory() as work:
            d = Delivery(self.c, work)
            d.read = lambda *a: None
            d.pods = lambda *a: {"items": []}

            def sync(record, guard):
                guard()
                self.syncs += 1
                if self.fail_sync:
                    raise TimeoutError("lost reply")

            d.sync = sync
            d.observe = lambda rec, sha: self.assertEqual(sha, self.fake.sha)
            worker = controller.Controller(self.c, self.j, d, self.fake, self.pm)
            if reconcile:
                worker.reconcile(7)
            elif stage:
                worker.stage(self.meta)
            else:
                worker.tick()

    def files(self):
        return git(self.remote, "ls-tree", "-r", "--name-only", "HEAD").splitlines()

    def test_single_approval(self):
        self.tick()
        self.tick()
        self.assertIn(
            "projects/project-a/go-api/stg/cluster-a-stg/target.yaml", self.files()
        )
        self.assertFalse(
            any(
                "/prd/" in path and path.endswith("target.yaml")
                for path in self.files()
            )
        )
        self.fake.voter = 401
        self.tick()
        self.tick()
        self.assertEqual(self.syncs, 1)
        self.assertEqual(self.j.get(self.issue)[0], "completed")
        self.assertEqual(
            [x for x in self.files() if "/prd/" in x and x.endswith("target.yaml")],
            ["projects/project-a/go-api/prd/cluster-a-prd/target.yaml"],
        )

    def test_unknown_result_blocks_retry(self):
        self.tick()
        self.fake.voter = 402
        self.fail_sync = True
        self.assertRaises(TimeoutError, self.tick)
        self.assertRaises(ValueError, self.tick)
        self.assertEqual(self.syncs, 1)
        self.assertEqual(self.j.get(self.issue)[0], "syncing")

    def test_read_only_reconciliation(self):
        self.tick()
        self.fake.voter = 401
        self.fail_sync = True
        self.assertRaises(TimeoutError, self.tick)
        before = git(self.remote, "rev-parse", "HEAD")
        self.tick(reconcile=True)
        self.assertEqual(self.j.get(self.issue)[0], "completed")
        self.assertEqual(self.syncs, 1)
        self.assertEqual(before, git(self.remote, "rev-parse", "HEAD"))

    def test_frozen(self):
        self.tick()
        self.fake.voter = 401
        (self.root / "STOP").touch()
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_stale_mr(self):
        self.tick()
        self.fake.voter = 401
        self.fake.mrsha = "f" * 40
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_withdraw(self):
        self.tick()
        self.fake.voter = 401
        self.fake.state = "closed"
        self.tick()
        self.assertEqual(self.j.get(self.issue)[0], "cancelled")
        self.assertFalse(self.fake.merged)

    def test_wrong_approver(self):
        self.tick()
        self.fake.voter = 301
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_scan_skipped(self):
        self.tick()
        self.fake.voter = 401
        self.fake.tasks[0]["status"] = "skipped"
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_changed_issue(self):
        self.tick()
        self.fake.voter = 402
        self.fake.form["purpose"] = "changed"
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_sql_rejected(self):
        self.fake.form["sql"] = "no"
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_signature_revoked(self):
        self.tick()
        self.fake.voter = 401
        self.sig = False
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_concurrent_writer(self):
        with tempfile.TemporaryDirectory() as w1, tempfile.TemporaryDirectory() as w2:
            a, b = Delivery(self.c, w1), Delivery(self.c, w2)
            ra = a.prepare("prd", "sha256:" + "a" * 64)
            rb = b.prepare("prd", "sha256:" + "b" * 64)
            a.push(ra, None, lambda: None, False)
            self.assertRaises(ValueError, b.push, rb, None, lambda: None, False)


if __name__ == "__main__":
    unittest.main()
