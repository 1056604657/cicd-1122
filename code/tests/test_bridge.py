"""API contracts exercised without a real token, network or registry."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "release-management" / "bridge")
)
import tempfile

import http_api
import supply
from journal import Journal


class SourceGate(unittest.TestCase):
    def sonar(self, revision="a", status="OK", ignored=False):
        responses = [
            {
                "task": {
                    "componentKey": "lab-1",
                    "status": "SUCCESS",
                    "id": "ce12",
                    "analysisId": "x",
                }
            },
            {"analyses": [{"key": "x", "revision": revision * 40}]},
            {
                "projectStatus": {
                    "status": status,
                    "conditions": [{"status": "OK"}],
                    "ignoredConditions": ignored,
                }
            },
        ]
        with (
            patch.dict(os.environ, SONAR_READ="not-a-secret"),
            patch.object(http_api, "call", side_effect=responses),
        ):
            http_api.sonar(
                {"source_id": 1, "sonar": "https://sonar.example.invalid"},
                "ce12",
                "a" * 40,
            )

    def test_analysis_revision(self):
        self.sonar()
        with self.assertRaises(ValueError):
            self.sonar("b")

    def test_gate_errors(self):
        with self.assertRaises(ValueError):
            self.sonar(status="ERROR")
        with self.assertRaises(ValueError):
            self.sonar(ignored=True)

    def test_signing_requires_independent_receipt(self):
        with patch.object(supply, "run") as command:
            with self.assertRaises(ValueError):
                supply.sign({}, {"pipeline": 4}, {"pipeline": 7})
            command.assert_not_called()

    def test_retagged(self):
        with patch.object(supply, "run", return_value="sha256:" + "b" * 64):
            with self.assertRaises(ValueError):
                supply.verify(
                    {"service": "go-api", "registry": "example.invalid/project-a"},
                    {"digest": "sha256:" + "a" * 64, "pipeline": 1},
                )

    def test_journal_survives_restart(self):
        with tempfile.TemporaryDirectory() as work:
            config = {
                "project": "project-a",
                "service": "go-api",
                "notifications": True,
                "source_id": 101,
                "requests_id": 102,
                "gitlab": "https://gitlab.example.invalid",
            }
            first = Journal(work, config)
            first.put("test", "syncing", {"pm": 1})
            first.close()
            second = Journal(work, config)
            try:
                self.assertEqual(second.get("test"), ("syncing", {"pm": 1}))
                with patch("journal.teams", side_effect=[OSError(), None]) as send:
                    second.flush()
                    second.flush()
                    second.flush()
                    self.assertEqual(send.call_count, 2)
                    self.assertEqual(second.get("test")[0], "syncing")
            finally:
                second.close()
