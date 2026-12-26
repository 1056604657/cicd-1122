import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release-management"))
from gate import Denied
from handoff import FILES, inspect


class Handoff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / ".scannerwork").mkdir()
        (self.root / "source.ref").write_text("1\n2\n" + "b" * 40 + "\n")
        (self.root / "bundle.tar").write_bytes(b"fixture")
        (self.root / ".scannerwork/report-task.txt").write_text(
            "projectKey=lab-1\nceTaskId=id\n"
        )
        (self.root / "sbom.cdx.json").write_text(
            '{"bomFormat":"CycloneDX","components":[{}]}'
        )
        self.report([])

    def report(self, findings):
        for name in ["source.json", "scan.json"]:
            (self.root / name).write_text(
                json.dumps(
                    {"SchemaVersion": 2, "Results": [{"Vulnerabilities": findings}]}
                )
            )
        (self.root / "evidence.sha256").write_text(
            "".join(
                hashlib.sha256((self.root / key).read_bytes()).hexdigest()
                + "  "
                + key
                + "\n"
                for key in sorted(FILES)
            )
        )

    def check(self):
        return inspect(self.root, "1", "2", "b" * 40)

    def test_artifact(self):
        self.assertEqual(self.check()["status"], "consistent_only")
        (self.root / "bundle.tar").write_bytes(b"replacement")
        self.assertRaises(Denied, self.check)

    def test_vulnerability(self):
        self.report([{"Severity": "HIGH"}])
        self.assertRaises(Denied, self.check)

    def test_wrong_pipeline(self):
        self.assertRaises(Denied, inspect, self.root, "1", "3", "b" * 40)
