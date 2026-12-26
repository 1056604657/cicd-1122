import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import intranet as net


class Intranet(unittest.TestCase):
    def setUp(self):
        self.site = json.loads(
            json.dumps(net.SITE)
            .replace("ccr.example.invalid", "ccr.lab.test")
            .replace("packages.example.invalid", "repo.lab.test")
        )
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.out = Path(work.name) / "deploy"

    def test_pins_after_render(self):
        net.render(net.ROOT, self.site, self.out)
        for app in net.APPS:
            path = self.out / "demo-projects" / app
            template = yaml.safe_load(
                (self.out / "ci-templates" / (app + ".yml")).read_text()
            )
            # Simulate the package job on a clean checkout with the upstream image/ artifact.
            copies = {
                "frontend-web": ("nginx.conf",),
                "node-api": ("package.json", "package-lock.json"),
                "python-api": ("requirements.txt",),
            }.get(app, ())
            (path / "image").mkdir()
            for filename in copies:
                shutil.copyfile(path / filename, path / "image" / filename)
            for job, files in (
                ("verify", ("verify.sh",) + net.EXTRA_PINS.get(app, ())),
                (
                    "package",
                    ("Dockerfile", "Dockerfile.dockerignore")
                    + tuple("image/" + name for name in copies),
                ),
            ):
                cmd = ["sh", "-ec", template[job]["before_script"][0]]
                subprocess.run(cmd, cwd=path, capture_output=True, check=True)
                for name in files:
                    with self.subTest(app=app, job=job, file=name):
                        file = path / name
                        old = file.read_bytes()
                        file.write_bytes(old + b"\n# tamper\n")
                        self.assertNotEqual(
                            subprocess.run(
                                cmd, check=False, cwd=path, capture_output=True
                            ).returncode,
                            0,
                        )
                        file.write_bytes(old)
        with self.assertRaises(ValueError):
            net.render(net.ROOT, self.site, self.out)

    def test_reject_unsafe_sites(self):
        for site in [
            net.SITE,
            dict(self.site, go="https://outside.test/go"),
            dict(self.site, npm="http://repo.lab.test/npm/"),
            dict(self.site, images="user@ccr.lab.test/library"),
            dict(self.site, hosts=["ccr.lab.test", "repo..lab.test"]),
            dict(self.site, hosts=["ccr.lab.test", "repo.lab.test:65536"]),
            dict(self.site, go="https://repo.lab.test/repo//go"),
            dict(self.site, go="https://repo.lab.test/repo/../go"),
        ]:
            with self.assertRaises(ValueError):
                net.render(net.ROOT, site, self.out)
            self.assertFalse(self.out.exists())

    def test_lock_drift(self):
        net.render(net.ROOT, self.site, self.out)
        path = self.out / "demo-projects/node-api/package-lock.json"
        path.write_text(
            path.read_text().replace(self.site["npm"], "https://outside.test/", 1)
        )
        with self.assertRaisesRegex(ValueError, "npm"):
            net.check(self.out, self.site)

    def test_no_direct_fallback(self):
        net.render(net.ROOT, self.site, self.out)
        src = self.out / "demo-projects"
        self.assertIn(
            "export GOPROXY=" + self.site["go"] + "\n",
            (src / "go-api/verify.sh").read_text(),
        )
        self.assertIn(
            "<mirrorOf>*</mirrorOf>", (src / "java-api/ci-settings.xml").read_text()
        )
        self.assertIn("--no-index", (src / "python-api/Dockerfile").read_text())
        for app in net.APPS:
            text = (src / app / "Dockerfile").read_text()
            self.assertIn("USER 10001:10001\n", text)
            self.assertEqual(text.count("FROM "), 1)

    def test_locked_package_integrity(self):
        net.render(net.ROOT, self.site, self.out)
        path = self.out / "demo-projects/frontend-web/package-lock.json"
        data = json.loads(path.read_text())
        pkg = next(v for k, v in data["packages"].items() if k)
        original = pkg.copy()
        for changes in (
            {"integrity": "missing"},
            {"link": True},
            {"resolved": self.site["npm"] + "../foreign.tgz"},
        ):
            pkg.clear()
            pkg.update(original, **changes)
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "npm"):
                net.check(self.out, self.site)

    def test_verify_script_must_be_reviewed_before_rewrite(self):
        net.render(net.ROOT, self.site, self.out)
        script = self.out / "demo-projects/python-api/verify.sh"
        script.write_text("exit 0")
        with self.assertRaisesRegex(ValueError, "changed verify.sh"):
            net.check(self.out, self.site)
