"""Rollback workflow contracts without GitLab credentials or network access."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

BRIDGE = Path(__file__).resolve().parents[1] / "release-management" / "bridge"
sys.path.insert(0, str(BRIDGE))

import recovery
import approval


class Control(unittest.TestCase):
    def setUp(self):
        self.c = json.loads((BRIDGE / "config.example.json").read_text())
        self.env = dict(
            CI_PIPELINE_SOURCE="web",
            CI_PIPELINE_ID="905",
            GITLAB_USER_ID="505",
            CI_COMMIT_SHA="f" * 40,
            ROLLBACK_ISSUE="7",
            ROLLBACK_TICKET="INC-42",
        )
        self.enterContext(patch.dict(os.environ, self.env))
        self.run_info = dict(
            id=905,
            project_id=104,
            source="web",
            ref="main",
            sha=self.env["CI_COMMIT_SHA"],
            user={"id": 505},
        )
        self.user = dict(id=505, state="active", access_level=40)
        self.branch = dict(protected=True, commit={"id": self.run_info["sha"]})
        results = {
            "/pipelines/905": self.run_info,
            "/repository/branches/main": self.branch,
            "/members/all/505": self.user,
        }
        self.enterContext(
            patch.object(recovery, "GitLab", return_value=results.__getitem__)
        )

    def test_web_operator_provenance(self):
        self.assertEqual(recovery.operator(self.c, 905), 505)
        for target, changed in [
            (self.run_info, dict(source="schedule")),
            (self.run_info, dict(id=900)),
            (self.run_info, dict(project_id=101)),
            (self.run_info, dict(ref="feature")),
            (self.branch, dict(protected=False)),
            (self.branch, dict(commit={"id": "a" * 40})),
            (self.user, dict(access_level=30)),
            (self.user, dict(state="blocked")),
            (self.user, dict(bot=True)),
            (self.c, dict(supplier_ids=[505])),
            (os.environ, dict(GITLAB_USER_ID="301")),
        ]:
            with self.subTest(changed=changed), patch.dict(target, changed):
                self.assertRaises(ValueError, recovery.operator, self.c, 905)

    def test_no_supplier_rollback_or_arbitrary_targets(self):
        self.assertEqual(recovery.inputs(), (7, "INC-42", 905))
        for key, value in [
            ("CI_PIPELINE_SOURCE", "schedule"),
            ("ROLLBACK_ISSUE", "0"),
            ("ROLLBACK_ISSUE", "-7"),
            ("ROLLBACK_TICKET", "NONE"),
            ("ROLLBACK_TICKET", "INC-3\n"),
            ("ROLLBACK_TICKET", "image:latest"),
        ]:
            with patch.dict(os.environ, {key: value}):
                self.assertRaises(ValueError, recovery.inputs)
        form = json.loads((BRIDGE / "request.example.json").read_text())
        for extra in [
            dict(scope="application-rollback"),
            dict(mode="B"),
            dict(kind="Rollback"),
            dict(target="other"),
            dict(legacy=True),
        ]:
            self.assertRaises(
                ValueError,
                approval.form_for,
                dict(description=json.dumps(form | extra)),
            )

    def test_fresh_rollback_scan_and_registry_pin(self):
        digest = "sha256:" + "d" * 64
        source = dict(
            image=recovery.supply.repository(self.c) + "@" + digest,
            issue=7,
            ticket="INC-42",
            pipeline=905,
            policy=approval.fingerprint(self.c),
        )
        with (
            patch.object(recovery.supply, "run", return_value=digest) as run,
            patch.object(recovery.supply, "rescan", return_value=22) as scan,
        ):
            result = recovery.scan(self.c, source)
            self.assertEqual(result["db_updated"], 22)
            scan.assert_called_once()
            self.assertEqual(
                run.call_args_list[0].args[:3], ("crane", "pull", source["image"])
            )
            for change in [
                dict(ticket="INC-99"),
                dict(issue=8),
                dict(image="other@" + digest),
                dict(pipeline=912),
                dict(policy="0" * 64),
            ]:
                self.assertRaises(ValueError, recovery.scan, self.c, source | change)
            run.return_value = "sha256:" + "e" * 64
            self.assertRaises(ValueError, recovery.scan, self.c, source)
            scan.assert_called_once()

    def test_shortest_expiry_controls_window(self):
        scan = {"checked": 100, "db_updated": 90}
        self.assertEqual(recovery.deadline(self.c, scan, {}, {}), 3700)
        self.c["max_age_seconds"] = 450
        self.assertEqual(recovery.deadline(self.c, scan, {}, {}), 550)
        self.c["security"]["db_max_age_seconds"] = 300
        self.assertEqual(recovery.deadline(self.c, scan, {}, {}), 390)
        self.c["security"]["tasks"] = [dict(name="extra", max_age_seconds=180)]
        report = {"extra": dict(finished_at=95, expires_at=199)}
        self.assertEqual(recovery.deadline(self.c, scan, report, {}), 198)
        self.c["legacy"] = {}
        self.assertEqual(
            recovery.deadline(self.c, scan, {}, {"stg": {}, "prd": report}), 198
        )

    def test_jobs_restricted_to_manual_and_isolated_roles(self):
        spec, config = yaml.safe_load_all((BRIDGE / "control.yml").read_text())
        inputs = spec["spec"]["inputs"]
        self.assertIn("rollback_request", inputs["action"]["options"])
        self.assertIn("rollback", inputs["action"]["options"])
        for job in ("rollback-source", "rollback-scan", "rollback-request", "rollback"):
            item = config[job]
            rules = (config[item["extends"]] if "extends" in item else item)["rules"]
            self.assertIn('$CI_PIPELINE_SOURCE == "web"', rules[0]["if"])
            self.assertEqual(
                item["tags"],
                ["pilot-quarantine" if job == "rollback-scan" else "pilot-controller"],
            )
            self.assertIn("controller.py " + job + " ", item["script"][0])
            if job != "rollback-scan":
                self.assertEqual(item["resource_group"], "pilot-writer")
            subprocess.run(["sh", "-n"], input=item["script"][0], text=True, check=True)

    def test_approval_project_accepts_only_supported_requests(self):
        script = yaml.safe_load((BRIDGE / "requests.yml").read_text())["validate"][
            "script"
        ][0]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "requests"
            root.mkdir()
            (root / "app.json").write_text(
                json.dumps(dict(id="app", request=dict(scope="application-only")))
            )
            base = dict(
                id="rb",
                request=dict(
                    scope="application-rollback", kind="Rollback", ticket="INC-42"
                ),
                previous_release="issue-1",
                previous_plan="abc",
                target=dict(image="ok", snapshot="prior"),
                scan=dict(source=dict(image="ok")),
                failed_target=dict(snapshot="current"),
            )
            for change in [
                {},
                dict(scan=dict(source=dict(image="wrong"))),
                dict(request=dict(scope="other")),
            ]:
                (root / "rb.json").write_text(json.dumps(base | change))
                run = subprocess.run(
                    ["sh", "-ec", script], cwd=folder, capture_output=True, check=False
                )
                self.assertEqual(run.returncode == 0, not change)
