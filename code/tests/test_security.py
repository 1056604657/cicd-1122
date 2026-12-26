"""No vendor system or real token required. All example hostnames are reserved."""

import contextlib
import copy
import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

BRIDGE = Path(__file__).resolve().parents[1] / "release-management" / "bridge"
sys.path.insert(0, str(BRIDGE))

import controller
import security
import settings
import supply
from approval import fingerprint


def config():
    c = json.loads(
        (BRIDGE / "config.example.json").read_text().replace(".invalid", ".test")
    )
    c.update(
        enabled=True,
        policy_revision="policy-12",
        admission_ca_sha256="1" * 64,
        notation_identity="x509.subject: C=CN, O=Lab, CN=Signer",
    )
    return c


class Registration(unittest.TestCase):
    def test_catalog(self):
        first = config()
        second = config()
        second.update(
            project="retail",
            service="checkout",
            registry="registry.local.test:443/retail",
            source_id=601,
            requests_id=602,
            control_id=603,
            admission_url="https://gate.retail.test/validate",
            argo_prd_user="system:serviceaccount:argocd:retail-checkout-prd-sync",
        )
        for key in ("namespaces", "clusters", "contexts", "smoke", "management"):
            second[key] = {
                env: v.replace("project-a", "retail-checkout")
                .replace("cluster-a", "cluster-b")
                .replace("go-api", "checkout")
                for env, v in second[key].items()
            }
        settings.validate_catalog([first, second])
        for key in (
            "source_id",
            "requests_id",
            "control_id",
            "admission_url",
            "clusters",
            "smoke",
        ):
            with self.subTest(key=key):
                self.assertRaises(
                    ValueError,
                    settings.validate_catalog,
                    [first, {**second, key: first[key]}],
                )
        self.assertRaises(
            ValueError,
            settings.validate_catalog,
            [first, dict(second, pm_ids=[301], supplier_ids=[999])],
        )
        self.assertRaises(
            ValueError,
            settings.validate_catalog,
            [first, dict(second, analysis_runners=[201], build_runners=[999])],
        )

    def test_same_project_shared_cluster(self):
        first = config()
        second = dict(
            first,
            service="another",
            control_id=105,
            source_id=106,
            admission_url="https://another.test/validate",
            smoke={
                k: v.replace("go-api", "another") for k, v in first["smoke"].items()
            },
        )
        self.assertRaises(ValueError, settings.validate_catalog, [first, second])
        second.update(
            namespaces={"stg": "another-stg", "prd": "another-prd"},
            argo_prd_user="system:serviceaccount:argocd:another-prd-sync",
        )
        settings.validate_catalog([first, second])

    def test_constraints(self):
        c = config()
        for change in (
            dict(enabled=False),
            dict(unknown=True),
            dict(service="../elsewhere"),
            dict(control_id=c["source_id"]),
            dict(pm_ids=c["supplier_ids"]),
            dict(supplier_ids=[True]),
            dict(analysis_runners=c["build_runners"]),
            dict(registry="https://untrusted.test/x"),
            dict(argo_server="--other"),
            dict(admission_url="https://internal.test/extra/validate"),
            dict(sonar="https://user@elsewhere.test"),
            dict(gitops="https://elsewhere.test/x.git"),
            dict(ci_config_path="profile.yml@company/ci:main"),
            dict(namespaces={"stg": "kube-system", "prd": "project-a-prd"}),
        ):
            with self.subTest(case=change):
                self.assertRaises(
                    ValueError, settings.validate_config, dict(c, **change)
                )

    def test_runner_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "service.json"
            path.write_text(json.dumps(config()))
            env = dict(
                CI_PROJECT_ID="104",
                CI_SERVER_URL=config()["gitlab"],
                CI_COMMIT_BRANCH="main",
                CI_COMMIT_REF_PROTECTED="true",
                CI_PIPELINE_SOURCE="schedule",
            )
            with (
                patch.object(
                    sys, "argv", ["controller.py", "collect", "--config", str(path)]
                ),
                patch.dict(os.environ, env),
                patch.object(supply, "collect") as collect,
            ):
                controller.main()
                collect.assert_called_once()
                for key in env:
                    with patch.dict(os.environ, {key: "wrong"}):
                        self.assertRaises(ValueError, controller.main)
                collect.assert_called_once()


class Gate(unittest.TestCase):
    def setUp(self):
        self.c = config()
        self.c["security"] = json.loads(
            (BRIDGE / "security.example.json").read_text().replace(".invalid", ".test")
        )
        settings.validate_config(self.c)
        now = int(time.time())
        self.now = now
        self.meta = dict(
            project=101,
            pipeline=912,
            checked=now - 60,
            sha="a" * 40,
            digest="sha256:" + "b" * 64,
            policy=fingerprint(self.c),
            db_updated=now - 60,
        )
        self.tested = dict(
            service="go-api",
            environment="stg",
            snapshot="d" * 64,
            revision="e" * 40,
            verified_at=now - 30,
            image=settings.repository(self.c) + "@" + self.meta["digest"],
        )
        self.enterContext(patch.dict(os.environ, SECURITY_READ="fixture"))
        self.http = self.enterContext(patch.object(security, "call"))
        self.http.return_value = self.result()

    def result(self, release=False):
        task = self.c["security"]["tasks"][int(release)]
        return dict(
            schema="security/v1",
            task=task["name"],
            phase=task["phase"],
            provider=task["provider"],
            subject=security.subject(
                self.c, self.meta, self.tested if release else None
            ),
            report_id="result-7",
            report_sha256="e" * 64,
            verdict="pass",
            finished_at=self.now - 10,
            expires_at=self.now + 600,
        )

    def test_both_providers_and_window(self):
        self.meta["security"] = security.assess(self.c, self.meta)
        self.assertIn("code-review", self.meta["security"])
        self.http.assert_called_with(
            "https://security.example.test/v1/results/101/912/candidate/code-review/"
            + "b" * 64,
            {"Authorization": "Bearer fixture"},
            limit=16384,
        )
        supply.verify_controls(self.c, self.meta)
        self.http.return_value = self.result(True)
        release = supply.release_controls(self.c, self.meta, self.tested)
        self.assertIn("application-test", release)
        supply.evidence_window(self.c, self.meta, release, self.now + 500)
        self.assertRaises(
            ValueError,
            supply.evidence_window,
            self.c,
            self.meta,
            release,
            self.now + 600,
        )

    def test_changed_or_unavailable_report(self):
        self.meta["security"] = security.assess(self.c, self.meta)
        self.http.return_value["report_sha256"] = "9" * 64
        self.assertRaises(ValueError, supply.verify_controls, self.c, self.meta)
        self.http.side_effect = TimeoutError
        self.assertRaises(TimeoutError, supply.verify_controls, self.c, self.meta)

    def test_reject_non_pass_and_cross_pipeline_evidence(self):
        for change in (
            dict(verdict="skip"),
            dict(verdict="pending"),
            dict(verdict="fail"),
            dict(report_id=""),
            dict(expires_at=self.now),
            dict(finished_at=self.now + 99),
            dict(finished_at=self.now - 86401),
            dict(finished_at=True),
            dict(provider="another"),
            dict(task="wrong"),
            dict(optional=True),
        ):
            with self.subTest(case=change):
                self.http.return_value = dict(self.result(), **change)
                self.assertRaises(ValueError, security.assess, self.c, self.meta)
        for key in self.result(True)["subject"]:
            self.http.return_value = self.result(True)
            self.http.return_value["subject"][key] = "another"
            self.assertRaises(
                ValueError, security.assess, self.c, self.meta, self.tested
            )
        self.http.return_value = dict(self.result(True), finished_at=self.now - 31)
        self.assertRaises(ValueError, security.assess, self.c, self.meta, self.tested)

    def test_invalid_or_unapplied_policy(self):
        policy = self.c["security"]
        for change in (
            dict(mode="builtin"),
            dict(tasks=[]),
            dict(tasks=policy["tasks"] * 2),
            dict(gateway="http://example.test"),
            dict(mode="off"),
            dict(db_max_age_seconds=0),
        ):
            self.assertRaises(
                ValueError,
                settings.validate_config,
                dict(self.c, security=dict(policy, **change)),
            )
        self.assertRaises(ValueError, supply.check_db_age, self.c, self.now - 172801)
        self.assertRaises(ValueError, supply.check_db_age, self.c, self.now + 120)
        with patch.dict(os.environ, SECURITY_READ=""):
            self.assertRaises(ValueError, security.assess, self.c, self.meta)
        self.http.assert_not_called()

    def test_signer_checks_image_before_signing(self):
        meta, self.c["security"] = self.meta, config()["security"]
        meta["policy"] = fingerprint(self.c)
        valid = {
            "User": "10001:10001",
            "Labels": {"org.opencontainers.image.revision": meta["sha"]},
        }
        for change in (
            dict(User="0"),
            dict(Labels={"org.opencontainers.image.revision": "d" * 40}),
        ):
            output = json.dumps(
                dict(os="linux", architecture="amd64", config=dict(valid, **change))
            )
            with patch.object(
                supply, "run", side_effect=[meta["digest"], output]
            ) as command:
                self.assertRaises(
                    ValueError, supply.sign, self.c, meta, copy.deepcopy(meta)
                )
                self.assertEqual(command.call_count, 2)


class Collect(unittest.TestCase):
    def test_receipt_chain(self):
        c = config()
        sha = "a" * 40
        content = {
            "bundle.tar": b"test image",
            ".scannerwork/report-task.txt": b"projectKey=lab-101\nceTaskId=analysis\n",
            "sbom.cdx.json": b'{"bomFormat":"CycloneDX","components":[{"name":"app","type":"application"}]}',
        }
        for name, kind in (
            ("source.json", "filesystem"),
            ("scan.json", "container_image"),
        ):
            content[name] = json.dumps(
                {
                    "SchemaVersion": 2,
                    "ArtifactType": kind,
                    "Results": [{"Target": "app"}],
                }
            ).encode()
        sums = {
            name: hashlib.sha256(data).hexdigest() for name, data in content.items()
        }
        content["source.ref"] = f"101\n912\n{sha}\n".encode()
        content["evidence.sha256"] = "".join(
            f"{h}  {name}\n" for name, h in sums.items()
        ).encode()
        content["bundle.sha256"] = f"{sums['bundle.tar']}  bundle.tar\n".encode()
        jobs = [
            dict(
                name=n,
                stage=supply.STAGES[n],
                id=i + 1,
                tag=False,
                ref="main",
                status="success",
                allow_failure=False,
                pipeline=dict(id=912, project_id=101),
                commit=dict(id=sha),
                runner=dict(id=202 if n == "quality" else 201),
            )
            for i, n in enumerate(sorted(supply.REQUIRED))
        ]

        def get(path, **kw):
            if path.startswith("/jobs/"):
                kw["output"].write_bytes(content[path.split("/artifacts/")[1]])
                return
            if path.startswith("/pipelines?"):
                return [{"id": 912}]
            if path.startswith("/pipelines/912/jobs"):
                return jobs
            return {
                "": dict(
                    id=101, ci_config_path=c["ci_config_path"], default_branch="main"
                ),
                "/pipelines/912": dict(
                    id=912,
                    project_id=101,
                    ref="main",
                    source="push",
                    sha=sha,
                    status="success",
                ),
                "/repository/branches/main": dict(protected=True, commit={"id": sha}),
            }[path]

        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.chdir(tmp),
            patch.object(supply, "GitLab", return_value=get),
            patch.object(supply, "sonar"),
            patch.object(supply, "rescan", return_value=int(time.time())),
            patch.object(supply, "run", return_value="sha256:" + "b" * 64),
        ):
            supply.collect(c, Path(tmp) / "quarantine")
            meta = json.loads(Path("receipt.json").read_text())
            self.assertEqual(
                meta, json.loads(Path("quarantine/receipt.json").read_text())
            )
            self.assertEqual(meta["evidence"]["scan.json"], sums["scan.json"])
            supply.verify_controls(c, meta)
            for change in (
                dict(stage="forged"),
                dict(tag=True),
                dict(allow_failure=True),
                dict(runner={"id": 0}),
                dict(pipeline={"id": 912, "project_id": 888}),
            ):
                with patch.dict(jobs[0], change):
                    self.assertRaises(ValueError, supply.source, c, get, 912)
