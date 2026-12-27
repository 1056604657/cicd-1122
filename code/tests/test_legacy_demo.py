"""The optional legacy profile is generated separately and only from trusted inputs."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import intranet
import legacy_demo as demo


class LegacyDemo(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "deploy"
        self.out = self.root / "variant"
        site = json.loads(
            json.dumps(intranet.SITE).replace(".example.invalid", ".lab.test")
        )
        intranet.render(intranet.ROOT, site, self.source)

    def test_generate_and_verify_handoff(self):
        demo.render(self.source, self.out)
        app = self.out / demo.SERVICE
        spec = yaml.safe_load((self.out / demo.PROFILE).read_text())
        self.assertIn("ccr.lab.test/", spec["verify"]["image"])
        self.assertIn("packages.lab.test/", (app / "verify.sh").read_text())
        self.assertIn("ci-templates-legacy", (app / ".gitlab-ci.yml").read_text())
        self.assertNotIn("APP_ENV", (app / "main.go").read_text())
        self.assertIn(
            'loadEnvironment("/app/config.json")', (app / "main.go").read_text()
        )
        self.assertIn(
            "COPY --chmod=0444 config.json /app/config.json",
            (app / "Dockerfile").read_text(),
        )
        self.assertEqual(
            (app / "Dockerfile.dockerignore").read_text().splitlines(),
            ["**", "!api", "!config.json"],
        )
        for name in ("go.mod", "go.sum"):
            self.assertEqual(
                (app / name).read_bytes(),
                (self.source / demo.SERVICE / name).read_bytes(),
            )
        for job in ("verify", "package"):
            subprocess.run(
                ["sh", "-ec", spec[job]["before_script"][0]],
                cwd=app,
                capture_output=True,
                check=True,
            )
        (app / "image").mkdir()
        final_command = (app / "verify.sh").read_text().splitlines()[-1]
        self.assertEqual(
            final_command, f"""printf '%s\\n' '{demo.STG}' > image/config.json"""
        )
        subprocess.run(["sh", "-ec", final_command], cwd=app, check=True)
        rule = json.loads(
            (self.source / "release-management/bridge/legacy.example.json").read_text()
        )["files"][0]
        self.assertEqual(intranet.digest(app / "image/config.json"), rule["stg_sha256"])
        self.assertTrue(
            all(
                b'"environment":"prd"' not in p.read_bytes()
                for p in self.out.rglob("*")
                if p.is_file()
            )
        )
        self.assertIn(
            'os.Getenv("APP_ENV")', (self.source / demo.SERVICE / "main.go").read_text()
        )

    def test_pristine_and_destination_checks(self):
        demo.render(intranet.ROOT, self.out)
        self.assertRaises(ValueError, demo.render, intranet.ROOT, self.out)
        self.assertRaises(ValueError, demo.render, self.source, self.source / "inside")

    def test_refuse_unreviewed_input(self):
        for name in demo.PINS:
            path = self.source / demo.SERVICE / name
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            self.assertRaises(ValueError, demo.render, self.source, self.out)
            path.write_bytes(original)
        link = self.source / demo.SERVICE / "main.go"
        link.unlink()
        link.symlink_to(intranet.ROOT / demo.SERVICE / "main.go")
        self.assertRaises(ValueError, demo.render, self.source, self.out)
        self.assertFalse(self.out.exists())
