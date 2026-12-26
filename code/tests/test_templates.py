import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return yaml.safe_load(path.read_text())


class Templates(unittest.TestCase):
    def test_entrypoints(self):
        common = read(ROOT / "ci-templates/common.yml")
        required = [
            "verify",
            "source-security",
            "quality",
            "package",
            "image-security",
            "candidate",
        ]
        for folder in (ROOT / "demo-projects").iterdir():
            if not folder.is_dir():
                continue
            entry = read(folder / ".gitlab-ci.yml")["include"][0]
            self.assertEqual(entry["file"], "/" + folder.name + ".yml")
            spec = read(ROOT / "ci-templates" / entry["file"][1:])
            self.assertEqual(spec["include"], [{"local": "/common.yml"}])
            jobs = common | spec
            for key in required:
                job = jobs[key]
                job = jobs.get(job.get("extends"), {}) | job
                self.assertFalse(job.get("allow_failure"))
                self.assertIn(job["stage"], common["stages"])
                self.assertTrue(all(isinstance(x, str) for x in job["script"]))
            self.assertTrue((folder / "Dockerfile").exists())
            self.assertTrue((folder / "verify.sh").exists())
