import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release-management"))
from gate import Denied, approve, authorize, recovery
from rehearse import POLICY, current, sample


class Release(unittest.TestCase):
    def setUp(self):
        self.policy = copy.deepcopy(POLICY)
        record = {
            "image": POLICY["registry"] + "/go-api@sha256:" + "a" * 64,
            "revision": "c" * 40,
            "snapshot": "d" * 64,
        }
        self.plan = sample("go-api", record, "e" * 64)
        self.now = 12
        self.sign()

    def sign(self, actor="pm-a"):
        self.approval = approve(self.plan, self.policy, actor, 8)
        self.state = current(self.plan)

    def run_step(self):
        return authorize(self.plan, self.policy, self.approval, self.state, self.now)

    def test_primary_or_backup(self):
        for who in POLICY["approvers"]:
            self.sign(who)
            self.assertEqual(self.run_step(), "SYNC_PINNED_TARGET")

    def test_wrong_approver(self):
        for actor in ["vendor-a", "pm-b", "ops-b", "dba-a"]:
            with self.assertRaises(Denied):
                self.sign(actor)

    def test_self(self):
        self.plan["requester"] = "pm-a"
        self.assertRaises(Denied, self.sign)

    def test_revoked_membership(self):
        self.policy["approvers"].remove("pm-a")
        self.assertRaises(Denied, self.run_step)

    def test_changed_plan(self):
        for key, value in [
            ("source", "f" * 40),
            ("revision", "f" * 40),
            ("snapshot", "f" * 64),
            ("service", "node-api"),
            ("cluster", "cluster-b-prd"),
            ("namespace", "other"),
            ("last_start", 22),
            ("reason", "changed"),
        ]:
            with self.subTest(key=key):
                original = self.plan[key]
                self.plan[key] = value
                self.assertRaises(Denied, self.run_step)
                self.plan[key] = original

    def test_drift_or_stop(self):
        for key, value in [
            ("live", "unexpected"),
            ("desired", "unverified"),
            ("registry_image", "replaced"),
            ("render", "different"),
            ("locked", False),
            ("phase", "unknown"),
            ("phase", "done"),
            ("revoked", True),
            ("frozen", True),
        ]:
            with self.subTest(key=key):
                self.state = current(self.plan)
                self.state[key] = value
                self.assertRaises(Denied, self.run_step)

    def test_time(self):
        for self.now in [9, 21, 26]:
            self.assertRaises(Denied, self.run_step)

    def test_special(self):
        self.plan.update(type="Special Release", urgency="")
        self.assertRaises(Denied, self.sign)
        self.plan["urgency"] = "service unavailable"
        self.sign()
        self.state["frozen"] = True
        self.assertRaises(Denied, self.run_step)

    def test_missing_check(self):
        del self.plan["checks"]["source"]
        self.assertRaises(Denied, self.sign)

    def test_override(self):
        self.plan["checks"]["quality"] = "timeout"
        self.plan["override"] = {
            "run": self.plan["run"],
            "step": "quality",
            "operator": "vendor-a",
            "reason": "scanner unavailable",
        }
        self.assertRaises(Denied, self.sign)
        self.plan["override"]["operator"] = "ops-b"
        self.sign()
        self.assertEqual(self.run_step(), "SYNC_PINNED_TARGET")
        self.plan["run"] = "next"
        self.assertRaises(Denied, self.sign)

    def test_failure_is_not_outage(self):
        self.plan["checks"]["quality"] = "failed"
        self.plan["override"] = {
            "run": self.plan["run"],
            "step": "quality",
            "operator": "ops-a",
            "reason": "failure",
        }
        self.assertRaises(Denied, self.sign)

    def test_rebuild(self):
        self.plan["image"] = self.plan["image"].replace("a" * 64, "b" * 64)
        self.assertRaises(Denied, self.sign)
        self.plan["mode"] = "C"
        self.assertRaises(Denied, self.sign)
        self.plan["mode"] = "B"
        self.assertRaises(Denied, self.sign)
        self.policy["modes"].append("B")
        self.plan["comparison"] = {
            "artifact": "sha256:" + "a" * 64,
            "tested_artifact": "sha256:" + "b" * 64,
            "only_allowed_config": True,
            "isolated_test": "pass",
        }
        self.assertRaises(Denied, self.sign)
        self.plan["comparison"]["artifact"] = self.plan["comparison"]["tested_artifact"]
        self.sign()
        self.assertEqual(self.run_step(), "SYNC_PINNED_TARGET")

    def test_sql(self):
        self.plan["sql"] = {
            "database": "orders",
            "reviewer": "dba-a",
            "rehearsed": True,
            "sha256": "a" * 64,
        }
        self.sign()
        self.assertEqual(self.run_step(), "WAIT_DBA")
        self.state["receipt"] = {
            "by": "dba-a",
            "release": "REL-0042",
            "database": "orders",
            "sha256": "b" * 64,
            "status": "done",
            "at": 11,
        }
        self.assertRaises(Denied, self.run_step)
        self.state["receipt"]["sha256"] = "a" * 64
        self.state["receipt"]["status"] = "unknown"
        self.assertRaises(Denied, self.run_step)
        self.state["receipt"]["status"] = "done"
        self.assertEqual(self.run_step(), "SYNC_PINNED_TARGET")
        self.plan["sql"]["database"] = "other"
        self.assertRaises(Denied, self.run_step)

    def test_recovery(self):
        self.state.update(
            phase="failed",
            compatible=True,
            recovery_revoked=False,
            desired=self.plan["snapshot"],
            verified_good=self.plan["baseline"],
        )
        params = (self.plan, self.policy, self.approval, self.state)
        self.assertEqual(recovery(*params, 21), self.plan["baseline"])
        self.assertRaises(Denied, recovery, *params, 31)
        self.state["compatible"] = False
        self.assertRaises(Denied, recovery, *params, 21)
