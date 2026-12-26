"""Regression checks for the approval boundary, queue and per-service state."""

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

BRIDGE = Path(__file__).resolve().parents[1] / "release-management" / "bridge"
sys.path.insert(0, str(BRIDGE))

import approval
import controller
import http_api
from journal import Journal


def config():
    return dict(
        gitlab="https://gitlab.example.invalid",
        project="billing",
        service="checkout",
        source_id=101,
        requests_id=102,
        bot_id=103,
        supplier_ids=[301],
        pm_ids=[401],
        rule="billing-production",
        notifications=False,
    )


class Approval(unittest.TestCase):
    def setUp(self):
        self.plan = {"id": "checkout-issue-7", "request": {"author": 301, "iid": 7}}
        self.ref = dict(
            plan=approval.fingerprint(self.plan),
            iid=9,
            sha="a" * 40,
            base="b" * 40,
            branch="release/checkout-issue-7",
            path="requests/checkout-issue-7.json",
        )
        self.mr = dict(
            iid=9,
            state="opened",
            author={"id": 103},
            sha=self.ref["sha"],
            source_project_id=102,
            target_project_id=102,
            source_branch=self.ref["branch"],
            head_pipeline={
                "sha": self.ref["sha"],
                "status": "success",
                "project_id": 102,
                "source": "merge_request_event",
            },
            target_branch="main",
            merge_user={"id": 103},
            merge_commit_sha="c" * 40,
        )
        self.branch = dict(protected=True, commit={"id": self.ref["base"]})
        self.commit = dict(id="c" * 40, parent_ids=[self.ref["base"], self.ref["sha"]])
        self.file = dict(
            content=base64.b64encode(approval.encode(self.plan).encode()).decode()
        )
        self.pm = dict(id=401, state="active", access_level=30)
        self.rule = dict(
            name="billing-production",
            approvals_required=1,
            approved=True,
            approved_by=[dict(id=401)],
            eligible_approvers=[dict(id=401)],
        )
        self.responses = {
            "/merge_requests/9": self.mr,
            "/merge_requests/9/versions": [
                dict(head_commit_sha=self.ref["sha"], base_commit_sha=self.ref["base"])
            ],
            "/merge_requests/9/diffs": [dict(new_file=True, new_path=self.ref["path"])],
            "/merge_requests/9/approval_state": dict(
                approval_rules_overwritten=False, rules=[self.rule]
            ),
            "/repository/branches/main": self.branch,
            "/repository/commits/" + self.commit["id"]: self.commit,
            "/members/all/401": self.pm,
        }
        self.review = approval.Review(config(), self.read)

    def read(self, path):
        if path.startswith("/repository/files/requests%2Fcheckout-issue-7.json?ref="):
            return self.file
        return self.responses[path]

    def approved(self, merged=False):
        return self.review.approved(self.ref, self.plan, merged)

    def test_request_pipeline(self):
        self.assertEqual(self.approved(), 401)
        for field, wrong in (("project_id", 101), ("source", "web"), ("sha", "0" * 40)):
            with patch.dict(self.mr["head_pipeline"], {field: wrong}):
                self.assertRaises(ValueError, self.approved)

    def test_request_file_checked_before_merge(self):
        self.file["content"] = "e30="
        self.assertRaisesRegex(ValueError, "release file", self.approved)

    def test_merged_ancestry(self):
        self.mr["state"] = "merged"
        self.branch["commit"]["id"] = self.commit["id"]
        self.assertEqual(self.approved(True), 401)
        self.commit["parent_ids"][0] = "d" * 40
        self.assertRaisesRegex(ValueError, "merge ancestry", self.approved, True)

    def test_revoked_pm(self):
        for change in (
            {"state": "blocked"},
            {"membership_state": "awaiting"},
            {"expires_at": "2001-01-01"},
            {"bot": True},
        ):
            with patch.dict(self.pm, change):
                self.assertRaises(ValueError, self.approved)
        self.rule["eligible_approvers"] = [{"id": 402}]
        self.assertRaises(ValueError, self.approved)

    def test_mr_change(self):
        for change in (
            {"iid": 8},
            {"squash": True},
            {"merge_when_pipeline_succeeds": True},
        ):
            with patch.dict(self.mr, change):
                self.assertRaises(ValueError, self.approved)
        self.branch["protected"] = False
        self.assertRaises(ValueError, self.approved)

    def test_duplicate_json_rejected(self):
        for payload in ('{"a":{"k":1,"k":2}}', '{"score":NaN}', '{"score":Infinity}'):
            self.assertRaises(ValueError, http_api.load_json, payload)

    def test_failed_sonar_condition(self):
        responses = [
            {
                "task": dict(
                    componentKey="lab-101", status="SUCCESS", id="task", analysisId="a"
                )
            },
            {"analyses": [dict(key="a", revision="b" * 40)]},
            {"projectStatus": dict(status="OK", conditions=[dict(status="ERROR")])},
        ]
        with (
            patch.dict(http_api.os.environ, SONAR_READ="test"),
            patch.object(http_api, "call", side_effect=responses),
        ):
            self.assertRaisesRegex(
                ValueError,
                "quality gate",
                http_api.sonar,
                dict(config(), sonar="https://sonar.example.invalid"),
                "task",
                "b" * 40,
            )

    def test_reject_implicit_auth_or_plain_http(self):
        for url in ("http://example.invalid", "https://@example.invalid"):
            self.assertRaises(ValueError, http_api.call, url, {})


class ScopeAndQueue(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.journal = Journal(self.path, config())
        self.addCleanup(self.journal.close)
        self.app = Mock()
        self.worker = controller.Controller(
            config(), self.journal, Mock(), self.app, Mock()
        )

    def test_wrong_service_state(self):
        self.journal.close()
        for change in (
            dict(project="another"),
            dict(service="catalog"),
            dict(source_id=777),
            dict(requests_id=111),
            dict(gitlab="https://other.example.invalid"),
        ):
            self.assertRaisesRegex(
                ValueError,
                "wrong service",
                Journal,
                self.path,
                dict(config(), **change),
            )

    def test_freeze_marker(self):
        (self.path / "STOP").symlink_to("not-present")
        self.assertRaises(ValueError, self.journal.guard)

    def test_rejected_ticket_does_not_block_newer_request(self):
        item = dict(
            iid=7,
            author={"id": 301},
            project_id=101,
            state="opened",
            labels=["release"],
            description='{"pipeline":1,"pipeline":2}',
        )
        self.app.side_effect = [
            [item],
            item,
            dict(id=301, state="active", access_level=30),
        ]
        self.assertRaises(approval.InvalidRequest, self.worker.tick)
        self.assertEqual(self.journal.get("checkout-issue-7")[0], "rejected")
        self.app.side_effect = [[item, dict(item, iid=10)]]
        with patch.object(self.worker, "propose") as propose:
            self.worker.tick()
            propose.assert_called_once_with("checkout-issue-10", 10)

    def test_do_not_drop_uncertain_writes(self):
        rid = "checkout-issue-7"
        self.journal.put(rid, "writing", {})
        self.assertRaisesRegex(ValueError, "in-flight", self.worker.tick)
        self.app.assert_not_called()
        self.assertEqual(self.journal.get(rid)[0], "writing")

    def test_next_page_after_terminal_tickets(self):
        old = dict(iid=7, author={"id": 301})
        self.journal.put("checkout-issue-7", "completed", {})
        self.app.side_effect = [[old] * 100, [dict(old, iid=10)]]
        with patch.object(self.worker, "propose") as propose:
            self.worker.tick()
            propose.assert_called_once_with("checkout-issue-10", 10)
        self.assertIn("page=2", self.app.call_args.args[0])

    def test_malformed_form_and_reversed_window(self):
        form = json.loads((BRIDGE / "request.example.json").read_text())
        item = dict(
            iid=7,
            author={"id": 301},
            project_id=101,
            state="opened",
            updated_at="now",
            labels=["release"],
        )
        for change in (
            dict(start=form["last_start"]),
            dict(pipeline=True),
            dict(scope="sql"),
        ):
            item["description"] = json.dumps(dict(form, **change))
            self.app.side_effect = [item, dict(id=301, state="active", access_level=30)]
            self.assertRaises(
                approval.InvalidRequest, approval.intent, config(), self.app, 7
            )
