"""Two-layer Docker save fixtures, with and without compressed base layers."""

import gzip
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BRIDGE = Path(__file__).resolve().parents[1] / "release-management/bridge"
sys.path.insert(0, str(BRIDGE))
import pair

STG = b'{"environment":"stg"}\n'
PRD = b'{"environment":"prd"}\n'
FILE = "app/config.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive(items):
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as result:
        for name, data in items:
            if isinstance(name, str):
                name = tarfile.TarInfo(name)
            name.size = len(data)
            result.addfile(name, io.BytesIO(data))
    return payload.getvalue()


def fixture(path, compressed=False, replacements=None, bad_diff=False):
    link = tarfile.TarInfo("usr/local/bin/tool")
    link.type = tarfile.SYMTYPE
    link.linkname = "../lib/tool"
    lower = archive([(link, b""), ("usr/local/lib/tool", b"unchanged")])
    upper = archive(replacements if replacements is not None else [(FILE, STG)])
    ids = ["sha256:" + sha(data) for data in [lower, upper]]
    if bad_diff:
        ids.reverse()
    config = {
        "architecture": "amd64",
        "os": "linux",
        "config": {"User": "10001:10001", "Entrypoint": ["/api"]},
        "rootfs": {"type": "layers", "diff_ids": ids},
        "history": [{"created_by": "base"}, {"created_by": "application"}],
    }
    blobs = {}

    def store(data):
        key = "blobs/sha256/" + sha(data)
        blobs[key] = data
        return key

    manifest = {
        "Config": store(json.dumps(config).encode()),
        "RepoTags": ["demo:stg"],
        "Layers": [
            store(gzip.compress(data, mtime=0) if compressed else data)
            for data in [lower, upper]
        ],
    }
    blobs["manifest.json"] = json.dumps([manifest]).encode()
    path.write_bytes(archive(blobs.items()))
    return config, [blobs[n] for n in manifest["Layers"]]


class Pair(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.config = self.root / FILE
        self.config.parent.mkdir()
        self.config.write_bytes(PRD)
        self.rules = json.loads((BRIDGE / "legacy.example.json").read_text())
        self.source = self.root / "bundle.tar"
        self.target = self.root / "prd.tar"

    def derive(self):
        return pair.derive(self.rules, self.source, self.target, self.root)

    def test_archive_parity_and_reproducibility(self):
        for compressed in (True, False):
            with self.subTest(compressed=compressed):
                base, layers = fixture(self.source, compressed)
                proof = self.derive()
                pair.check_proof(self.rules, proof)
                with tarfile.open(self.target) as prd:
                    (manifest,) = json.load(prd.extractfile("manifest.json"))
                    cfg = json.load(prd.extractfile(manifest["Config"]))
                    self.assertEqual(cfg["config"], base["config"])
                    self.assertEqual(
                        cfg["rootfs"]["diff_ids"][:-1], base["rootfs"]["diff_ids"]
                    )
                    contents = [prd.extractfile(n).read() for n in manifest["Layers"]]
                    self.assertEqual(contents[:-1], layers)
                    overlay = (
                        gzip.decompress(contents[-1]) if compressed else contents[-1]
                    )
                    self.assertEqual(proof["layer_sha256"], sha(overlay))
                    with tarfile.open(fileobj=io.BytesIO(overlay)) as changes:
                        self.assertEqual(changes.getnames(), [FILE])
                        self.assertEqual(changes.extractfile(FILE).read(), PRD)
                second = self.root / "second.tar"
                pair.derive(self.rules, self.source, second, self.root)
                self.assertEqual(self.target.read_bytes(), second.read_bytes())
                second.unlink()
                self.target.unlink()

    @unittest.skipUnless(shutil.which("crane"), "optional local crane binary")
    def test_crane_docker_archives(self):
        def digest(path):
            return subprocess.check_output(
                ["crane", "digest", "--tarball", path], text=True
            ).strip()

        for compressed in (True, False):
            fixture(self.source, compressed)
            self.derive()
            parent = digest(self.source)
            target = digest(self.target)
            self.assertRegex(target, "^sha256:[0-9a-f]{64}$")
            self.assertNotEqual(target, parent)
            self.target.unlink()

    def test_bad_policy_or_changed_proof(self):
        fixture(self.source)
        proof = self.derive()
        pair.check_proof(self.rules, proof)
        rule = self.rules["files"][0]
        for name in [
            "app/config.json",
            "/app/../config.json",
            "/etc/shadow",
            "/app/start.sh",
            "/app//config.json",
            "/app/.wh.config.json",
        ]:
            self.assertRaises(
                ValueError, pair.validate, {"files": [dict(rule, path=name)]}
            )
        for policy in [
            {"files": []},
            {"files": [rule, rule]},
            {"files": [dict(rule, trusted=True)]},
        ]:
            self.assertRaises(ValueError, pair.validate, policy)
        rule["prd_sha256"] = "a" * 64
        self.assertRaises(ValueError, pair.check_proof, self.rules, proof)

    def test_source_bytes_and_input_layer_pins(self):
        for items in [
            [],
            [(FILE, b"foreign")],
            [(FILE, STG), (FILE, STG)],
            [(FILE, STG), ("app/.wh.config.json", b"")],
            [(FILE, STG), ("app/../escape", b"")],
        ]:
            fixture(self.source, replacements=items)
            self.assertRaises(ValueError, self.derive)
        inaccessible = tarfile.TarInfo(FILE)
        inaccessible.mode = 0o600
        fixture(self.source, replacements=[(inaccessible, STG)])
        self.assertRaises(ValueError, self.derive)
        fixture(self.source, bad_diff=True)
        self.assertRaises(ValueError, self.derive)

    def test_deny_executable_special_and_linked_files(self):
        for name, kind in [
            (FILE, tarfile.SYMTYPE),
            ("app", tarfile.SYMTYPE),
            ("alias", tarfile.LNKTYPE),
            (FILE, tarfile.FIFOTYPE),
            (FILE, tarfile.REGTYPE),
        ]:
            item = tarfile.TarInfo(name)
            item.type = kind
            item.mode = 0o755
            item.linkname = FILE
            items = [(item, STG if kind == tarfile.REGTYPE else b"")]
            if name != FILE:
                items.append((FILE, STG))
            fixture(self.source, replacements=items)
            self.assertRaises(ValueError, self.derive)

    def test_invalid_mounted_file_or_replaced_output(self):
        fixture(self.source)
        self.config.write_bytes(b"not approved")
        self.assertRaises(ValueError, self.derive)
        replacement = self.root / "outside"
        replacement.write_bytes(PRD)
        self.config.unlink()
        self.config.symlink_to(replacement)
        self.assertRaises(ValueError, self.derive)
        self.config.unlink()
        self.config.write_bytes(PRD)
        emit = pair._emit

        def bad_output(*args):
            emit(*args)
            data = self.target.read_bytes()
            self.target.write_bytes(data.replace(b"unchanged", b"CHANGED!!"))

        with patch.object(pair, "_emit", side_effect=bad_output):
            self.assertRaises(ValueError, self.derive)


if __name__ == "__main__":
    unittest.main()
