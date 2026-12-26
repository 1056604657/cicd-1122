import subprocess
import tempfile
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

    def test_named_stage_contract_and_credentials(self):
        common = read(ROOT / "ci-templates/common.yml")
        self.assertEqual(
            common["stages"], ["verify", "quality", "package", "inspect", "candidate"]
        )
        self.assertEqual(common["default"]["tags"], ["lab-build"])
        self.assertEqual(common[".quality"]["tags"], ["lab-analysis"])
        self.assertIn("CI_COMMIT_REF_PROTECTED", common["candidate"]["rules"][0]["if"])
        self.assertEqual(common["variables"]["GIT_STRATEGY"], "clone")
        for stage, needs in {
            ".quality": ["verify"],
            ".package": ["verify"],
            "image-security": ["package"],
            "candidate": ["package", "source-security", "quality", "image-security"],
        }.items():
            self.assertEqual(common[stage]["dependencies"], needs)
        for job in ("image-security", "candidate"):
            self.assertEqual(common[job]["variables"]["GIT_STRATEGY"], "empty")
        for key, job in common.items():
            if isinstance(job, dict) and "stage" in job:
                self.assertEqual(job["artifacts"]["access"], "maintainer")
                text = "\n".join(job["script"])
                self.assertNotRegex(
                    text,
                    r"REQUESTS_BOT|SOURCE_READ|SECURITY_READ|KUBECONFIG|docker\.sock|argon?cd ",
                )
                if key != ".quality":
                    self.assertIn('test -z "${SONAR_TOKEN:-}"', text)

    def test_shell_syntax_and_pin_contract(self):
        common = read(ROOT / "ci-templates/common.yml")
        for folder in (ROOT / "demo-projects").iterdir():
            if not folder.is_dir():
                continue
            self.assertEqual(
                read(folder / ".gitlab-ci.yml")["include"][0]["ref"], "lab-v0.12"
            )
            spec = read(ROOT / "ci-templates" / (folder.name + ".yml"))
            self.assertIn("sha256sum -c", spec["verify"]["before_script"][0])
            self.assertIn("sha256sum -c", spec["package"]["before_script"][0])
            subprocess.run(["sh", "-n", str(folder / "verify.sh")], check=True)
            for key in (
                "verify",
                "source-security",
                "quality",
                "package",
                "image-security",
                "candidate",
            ):
                job = common["." + key] | spec[key] if key in spec else common[key]
                cmd = "\n".join(job.get("before_script", []) + job["script"])
                subprocess.run(["sh", "-n"], input=cmd, check=True, text=True)

    def test_links_and_existing_outputs_blocked_before_supplier_scripts(self):
        common = read(ROOT / "ci-templates/common.yml")
        script = "\n".join(common[".verify"]["script"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "verify.sh").write_text("touch ran && mkdir image")
            for path in ("target", "coverage.xml", "image", ".gitmodules"):
                item = root / path
                item.touch()
                self.assertNotEqual(
                    subprocess.run(
                        ["sh", "-ec", script], check=False, cwd=root
                    ).returncode,
                    0,
                )
                self.assertFalse((root / "ran").exists())
                item.unlink()
            item = root / "data"
            item.symlink_to("missing")
            self.assertNotEqual(
                subprocess.run(["sh", "-ec", script], check=False, cwd=root).returncode,
                0,
            )
            self.assertFalse((root / "ran").exists())
            item.unlink()
            result = subprocess.run(
                ["sh", "-ec", script],
                check=False,
                cwd=root,
                env={"SONAR_TOKEN": "misconfigured"},
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / "ran").exists())

    def test_scanner_settings_controlled_by_template(self):
        common = read(ROOT / "ci-templates/common.yml")
        for key in ("source-security", "image-security"):
            script = "\n".join(common[key]["script"])
            for option in (
                "--config ",
                "--secret-config ",
                "--ignorefile /dev/null",
                "--offline-scan",
                "--skip-check-update",
                "--skip-version-check",
                "--skip-vex-repo-update",
                "--disable-telemetry",
                "--scanners vuln,secret --severity CRITICAL,HIGH --exit-code 1",
            ):
                self.assertIn(option, script)
            self.assertIn("env -i ", script)
        self.assertIn(
            "--image-config-scanners secret", common["image-security"]["script"][-1]
        )
        quality = "\n".join(common[".quality"]["script"])
        self.assertIn("test ! -e sonar-project.properties", quality)
        self.assertIn("-Dsonar.qualitygate.wait=true", quality)
