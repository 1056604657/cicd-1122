"""Quarantine → upload → signer → release controls for the legacy profile."""

import copy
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
import pair
import security
import settings
import supply


class DualSupply(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.c = c = json.loads(
            (BRIDGE / "config.example.json").read_text().replace(".invalid", ".test")
        )
        c.update(
            enabled=True,
            policy_revision="legacy-test",
            admission_ca_sha256="1" * 64,
            notation_identity="x509.subject: CN=Lab",
            legacy=json.loads((BRIDGE / "legacy.example.json").read_text()),
            security=json.loads(
                (BRIDGE / "security.example.json")
                .read_text()
                .replace(".invalid", ".test")
            ),
        )
        c["security"]["tasks"].append(
            dict(
                name="isolated-production-test",
                phase="release",
                provider="internal",
                max_age_seconds=600,
            )
        )
        settings.validate_config(c)
        self.now = int(time.time())
        self.enterContext(patch.dict(os.environ, SECURITY_READ="fixture"))
        self.gateway = self.enterContext(
            patch.object(security, "call", side_effect=self.report)
        )

        source = self.root / "bundle.tar"
        source.write_bytes(b"source")
        self.meta = meta = dict(
            project=c["source_id"],
            sha="a" * 40,
            pipeline=912,
            policy=supply.fingerprint(c),
            checked=self.now - 120,
            db_updated=self.now - 130,
            digest="sha256:" + "b" * 64,
            archive=supply.file_hash(source),
        )
        meta["security"] = security.assess(c, meta)
        self.tested = dict(
            environment="stg",
            service=c["service"],
            image=settings.repository(c) + "@" + meta["digest"],
            revision="6" * 40,
            snapshot="7" * 64,
            verified_at=self.now - 60,
        )

        def derive(policy, original, target):
            self.assertEqual(original, source)
            target.write_bytes(b"reviewed")
            return dict(
                schema="config-layer/v1",
                files=policy["files"],
                base_rootfs_sha256="4" * 64,
                layer_sha256="5" * 64,
                runtime_sha256="6" * 64,
            )

        def scan(cfg, archive, cache, *, reports):
            self.assertEqual(archive.read_bytes(), b"reviewed")
            (reports / "production.scan.json").write_bytes(b"scan")
            (reports / "production.sbom.cdx.json").write_bytes(b"sbom")
            return self.now - 140

        with (
            patch.object(pair, "derive", side_effect=derive),
            patch.object(supply, "scan_with_cache", side_effect=scan),
            patch.object(supply, "run", return_value="sha256:" + "d" * 64),
        ):
            supply.prepare_production(c, meta, self.root)
        self.prd = meta["production"]
        (self.root / "receipt.json").write_text(json.dumps(meta))

    def report(self, url, headers, limit):
        endpoint, task_name, digest = url.split("/")[-3:]
        item = self.meta if self.meta["digest"][7:] == digest else self.prd
        task = next(t for t in self.c["security"]["tasks"] if t["name"] == task_name)
        return dict(
            schema="security/v1",
            phase=endpoint,
            task=task_name,
            provider=task["provider"],
            subject=security.subject(
                self.c, item, self.tested if endpoint == "release" else None
            ),
            report_id="report-" + task_name,
            report_sha256=digest,
            verdict="pass",
            finished_at=self.now - 10,
            expires_at=self.now + 900,
        )

    def test_policy_requires_isolated_production_check(self):
        for change in (dict(phase="candidate"), dict(name="other-test")):
            with patch.dict(self.c["security"]["tasks"][-1], change):
                self.assertRaises(ValueError, settings.validate_config, self.c)
        self.assertRaises(
            ValueError, settings.validate_config, dict(self.c, legacy=None)
        )
        self.assertRaises(ValueError, settings.validate_config, dict(self.c, legacy={}))

    def test_evidence_scope_and_validity(self):
        c, meta = self.c, self.meta
        supply.verify_controls(c, meta)
        release = supply.release_controls(c, meta, self.tested)
        self.assertEqual(set(release["stg"]), {"application-test"})
        self.assertEqual(
            set(release["prd"]), {"application-test", "isolated-production-test"}
        )
        self.assertEqual(self.gateway.call_count, 5)
        supply.evidence_window(c, meta, release, self.now + 580)
        self.assertRaises(
            ValueError, supply.evidence_window, c, meta, release, self.now + 591
        )
        # Even with a freshly sealed receipt the PRD DB's age must be checked.
        self.prd["db_updated"] = self.now - c["security"]["db_max_age_seconds"] + 60
        meta["pair_sha256"] = supply.pair_fingerprint(meta)
        self.assertRaises(
            ValueError, supply.evidence_window, c, meta, release, self.now + 100
        )
        self.prd["db_updated"] -= 120
        meta["pair_sha256"] = supply.pair_fingerprint(meta)
        self.assertRaises(ValueError, supply.verify_controls, c, meta)

    def test_release_rejects_stg_replay_and_wrong_parent(self):
        for field in ("digest", "stg_digest", "stg_snapshot", "stg_revision"):

            def mismatch(url, headers, limit):
                response = self.report(url, headers, limit)
                if response["task"] == "isolated-production-test":
                    response["subject"][field] = "unrelated"
                return response

            self.gateway.side_effect = mismatch
            self.assertRaises(
                ValueError, supply.release_controls, self.c, self.meta, self.tested
            )
        self.gateway.side_effect = TimeoutError
        self.assertRaises(
            TimeoutError, supply.release_controls, self.c, self.meta, self.tested
        )

    def test_no_downgrade_or_pair_substitution(self):
        single = dict(self.c)
        del single["legacy"]
        self.assertRaises(ValueError, supply.production, single, self.meta)
        self.assertRaises(ValueError, supply.production, self.c, {})
        for change in (
            dict(digest=self.meta["digest"]),
            dict(stg_digest="sha256:" + "0" * 64),
            dict(pipeline=913),
            dict(archive=self.meta["archive"]),
            dict(sha="c" * 40),
            dict(comparison=dict(self.prd["comparison"], files=[])),
        ):
            bad = dict(self.meta, production=dict(self.prd, **change))
            bad["pair_sha256"] = supply.pair_fingerprint(bad)
            self.assertRaises(ValueError, supply.production, self.c, bad)
        self.prd["digest"] = "sha256:" + "0" * 64
        self.assertRaises(ValueError, supply.verify, self.c, self.meta)

    def test_upload_requires_both_immutable_handoffs(self):
        with (
            patch.object(
                supply, "run", side_effect=[self.meta["digest"], self.prd["digest"]]
            ),
            patch.object(supply, "push_image") as push,
        ):
            self.assertEqual(supply.publish(self.c, self.root), self.meta)
            self.assertEqual(push.call_count, 2)
        for name in (
            "production.sbom.cdx.json",
            "production.scan.json",
            "production.tar",
        ):
            path = self.root / name
            original = path.read_bytes()
            path.write_bytes(b"changed")
            with (
                patch.object(
                    supply, "run", side_effect=[self.meta["digest"], self.prd["digest"]]
                ),
                patch.object(supply, "push_image") as push,
            ):
                self.assertRaises(ValueError, supply.publish, self.c, self.root)
                push.assert_not_called()
            path.write_bytes(original)

    def test_sign_and_verify_both_or_deny(self):
        repo = settings.repository(self.c)
        tags = {
            repo + ":candidate-912": self.meta["digest"],
            repo + ":candidate-912-prd": self.prd["digest"],
        }
        signed = []
        verified = []

        def command(*args):
            match args[:2]:
                case ("crane", "digest"):
                    return tags[args[2]] if args[2] in tags else args[2].split("@")[1]
                case ("crane", "config"):
                    return json.dumps(
                        {
                            "os": "linux",
                            "architecture": "amd64",
                            "config": {
                                "User": "10001:10001",
                                "Labels": {
                                    "org.opencontainers.image.revision": self.meta[
                                        "sha"
                                    ]
                                },
                            },
                        }
                    )
                case ("notation", "sign"):
                    signed.append(args[-1])
                case ("notation", "verify"):
                    verified.append(args[-1])
                case _:
                    raise AssertionError(args)

        with (
            patch.object(supply, "run", side_effect=command),
            patch.object(supply, "strict_policy"),
        ):
            bad = copy.deepcopy(self.meta)
            bad["production"]["digest"] = "sha256:" + "9" * 64
            bad["pair_sha256"] = supply.pair_fingerprint(bad)
            self.assertRaises(ValueError, supply.sign, self.c, self.meta, bad)
            self.assertFalse(signed)
            supply.sign(self.c, self.meta, copy.deepcopy(self.meta))
            self.assertEqual(signed, [repo + "@" + digest for digest in tags.values()])
            self.assertEqual(verified, signed)
            tags[repo + ":candidate-912-prd"] = "sha256:" + "9" * 64
            self.assertRaises(ValueError, supply.verify, self.c, self.meta)
