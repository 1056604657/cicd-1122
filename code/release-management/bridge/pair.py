"""Mode B: append one reviewed, non-secret configuration layer in quarantine.

The only input image is the independently checked STG Docker archive. There is
no PRD Dockerfile, supplier-provided comparison, filesystem extraction or code
execution. Lower layers (including old STG config) remain visible to readers.
"""

import gzip
import hashlib
import io
import json
import re
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from http_api import check, load_json

CONFIG_ROOT = Path("/etc/delivery/legacy")
LIMIT = 1024**2
HASH = re.compile("[a-f0-9]{64}")
CONFIG_PATH = re.compile(
    r"/(?:app|opt|srv|workspace|config|etc/app|usr/src/app|usr/share/nginx/html)/"
    r"(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*/)*[a-zA-Z0-9_-][a-zA-Z0-9_.-]*"
    r"\.(?:json|ya?ml|properties|ini|toml)"
)


def validate(legacy):
    check(isinstance(legacy, dict) and set(legacy) == {"files"}, "legacy policy")
    files = legacy["files"]
    check(type(files) is list and 1 <= len(files) <= 16, "configuration count")
    seen = set()
    for rule in files:
        check(
            isinstance(rule, dict)
            and set(rule) == {"path", "stg_sha256", "prd_sha256"},
            "configuration rule",
        )
        path = rule["path"]
        check(
            isinstance(path, str)
            and len(path) <= 100
            and CONFIG_PATH.fullmatch(path)
            and path not in seen,
            "application configuration path",
        )
        seen.add(path)
        check(
            all(
                isinstance(rule[k], str) and HASH.fullmatch(rule[k])
                for k in ("stg_sha256", "prd_sha256")
            )
            and rule["stg_sha256"] != rule["prd_sha256"],
            "pin both distinct configuration hashes",
        )


def check_proof(legacy, proof):
    validate(legacy)
    hashes = {"base_rootfs_sha256", "runtime_sha256", "layer_sha256"}
    check(
        isinstance(proof, dict)
        and set(proof) == hashes | {"schema", "files"}
        and proof["schema"] == "config-layer/v1"
        and proof["files"] == legacy["files"]
        and all(isinstance(proof[k], str) and HASH.fullmatch(proof[k]) for k in hashes),
        "configuration proof",
    )


def _encode(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _relative(name):
    name = name.removeprefix("./")
    check(
        name and "\\" not in name and not set(name.split("/")) & {"", "..", "."},
        "ambiguous archive path",
    )
    return name


@contextmanager
def _image(path):
    # Only the Docker manifest is used, including for BuildKit's hybrid export.
    with tarfile.open(path, "r:") as src:
        members = {}
        for i, item in enumerate(src):
            check(i < 1024, "too many archive members")
            if item.isdir():
                continue
            check(
                item.name not in members and item.isfile() and not item.issparse(),
                "invalid archive member",
            )
            check(_relative(item.name) == item.name, "non-canonical archive member")
            members[item.name] = item

        def document(name):
            check(name in members and members[name].size <= 4 * LIMIT, "image metadata")
            return load_json(src.extractfile(members[name]).read())

        manifest = document("manifest.json")
        check(
            type(manifest) is list and len(manifest) == 1, "one Docker image required"
        )
        image = manifest[0]
        config = document(image["Config"])
        layers = image["Layers"]
        check(
            type(layers) is list
            and 1 <= len(layers) <= 128
            and all(n in members for n in layers)
            and config["os"] == "linux"
            and config["architecture"] == "amd64"
            and config["rootfs"]["type"] == "layers"
            and type(config["rootfs"]["diff_ids"]) is list
            and len(config["rootfs"]["diff_ids"]) == len(layers),
            "Docker image platform or layers",
        )
        yield src, config, [members[n] for n in layers]


def _inspect(src, layers, config, rules):
    # Check the original files against the effective layer paths. Never follow
    # links. Fail closed on any ambiguous history affecting a protected path.
    targets = set(rules)
    parents = {str(p) for n in targets for p in PurePosixPath(n).parents}
    guarded = targets | parents
    found = {}
    remaining = 4 * 1024**3
    count = 0
    compressed = None
    for member, diff_id in zip(layers, config["rootfs"]["diff_ids"], strict=True):
        data = src.extractfile(member)
        gz = data.read(2) == b"\x1f\x8b"
        data.seek(0)
        # crane's Docker tar reader determines compression from the first layer.
        check(compressed is None or compressed == gz, "mixed layer compression")
        compressed = gz
        stream = gzip.GzipFile(fileobj=data) if gz else data
        h = hashlib.sha256()
        with tempfile.TemporaryFile() as plain:
            while block := stream.read(LIMIT):
                remaining -= len(block)
                check(remaining >= 0, "unpacked image too large")
                h.update(block)
                plain.write(block)
            check(
                diff_id == "sha256:" + h.hexdigest(), "base layer differs from config"
            )
            plain.seek(0)
            with tarfile.open(fileobj=plain, mode="r:") as layer:
                for item in layer:
                    count += 1
                    check(count <= 250000, "too many layer entries")
                    if item.isdir() and item.name == ".":
                        continue
                    name = _relative(item.name)
                    entry = PurePosixPath(name)
                    if entry.name.startswith(".wh."):
                        check(
                            str(entry.parent / entry.name[4:]) not in guarded
                            and not (
                                entry.name == ".wh..wh..opq"
                                and str(entry.parent) in parents
                            ),
                            "configuration hidden by whiteout",
                        )
                    if item.islnk():
                        check(
                            _relative(item.linkname) not in guarded,
                            "configuration hard link",
                        )
                    if name in parents:
                        check(item.isdir(), "configuration ancestor is not a directory")
                    if name not in targets:
                        if any(name.startswith(path + "/") for path in targets):
                            raise ValueError("configuration path is a directory")
                        continue
                    # Signed containers run as 10001:10001. Preserve existing
                    # ownership and mode, but reject unreadable data files.
                    read_bit = (
                        0o400
                        if item.uid == 10001
                        else 0o040
                        if item.gid == 10001
                        else 0o004
                    )
                    check(
                        name not in found
                        and item.mode & read_bit
                        and item.isfile()
                        and not item.issparse()
                        and not item.mode & 0o7111
                        and 0 < item.size <= LIMIT
                        and not any("xattr" in k.lower() for k in item.pax_headers),
                        "STG configuration must be a unique non-executable file",
                    )
                    contents = layer.extractfile(item).read()
                    _check_file(contents, rules[name]["stg_sha256"])
                    found[name] = item.mode, item.uid, item.gid
    check(found.keys() == targets, "missing STG configuration")
    return found, compressed


def _check_file(contents, expected):
    check(
        0 < len(contents) <= LIMIT
        and not contents.startswith(b"#!")
        and b"\0" not in contents
        and contents.decode("utf-8").strip()
        and _sha(contents) == expected,
        "configuration bytes differ from approved hash or invalid text",
    )


def _add(dest, name, content, attributes=(0o644, 0, 0)):
    member = tarfile.TarInfo(name)
    member.mode, member.uid, member.gid = attributes
    member.size = len(content)
    dest.addfile(member, io.BytesIO(content))


def _overlay(directory, rules, attributes):
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w", format=tarfile.USTAR_FORMAT) as layer:
        for name, rule in sorted(rules.items()):
            path = directory / name
            check(
                path.resolve() == path.absolute()
                and path.is_file()
                and path.stat().st_nlink == 1,
                "private PRD configuration file required",
            )
            with path.open("rb") as f:
                contents = f.read(LIMIT + 1)
            _check_file(contents, rule["prd_sha256"])
            _add(layer, name, contents, attributes[name])
    return payload.getvalue()


def _emit(src, layers, config, overlay, gz, output):
    # Keep every input layer byte-identical. The outer archive is a minimal
    # Docker save archive with no stale OCI index, foreign URLs or source tags.
    config_data = _encode(config)
    config_name = _sha(config_data) + ".json"
    names = [f"layer-{n}.tar" + (".gz" if gz else "") for n in range(len(layers) + 1)]
    manifest = [{"Config": config_name, "Layers": names, "RepoTags": ["reviewed:prd"]}]
    with tarfile.open(output, mode="x", format=tarfile.USTAR_FORMAT) as dest:
        _add(dest, "manifest.json", _encode(manifest))
        _add(dest, config_name, config_data)
        for i, old in enumerate(layers):
            member = tarfile.TarInfo(names[i])
            member.size = old.size
            dest.addfile(member, src.extractfile(old))
        _add(dest, names[-1], gzip.compress(overlay, mtime=0) if gz else overlay)


def derive(legacy, source, output, directory=CONFIG_ROOT):
    """Return evidence only after re-reading and comparing the emitted archive."""
    validate(legacy)
    rules = {r["path"][1:]: r for r in legacy["files"]}
    with _image(source) as (src, base, layers):
        attributes, gz = _inspect(src, layers, base, rules)
        overlay = _overlay(directory, rules, attributes)
        ids = base["rootfs"]["diff_ids"]
        config = dict(base)
        config["rootfs"] = dict(
            base["rootfs"], diff_ids=ids + ["sha256:" + _sha(overlay)]
        )
        config["history"] = base.get("history", []) + [
            {"created_by": "reviewed configuration"}
        ]
        _emit(src, layers, config, overlay, gz, output)
        with _image(output) as (prd, actual, derived):
            check(
                _encode(actual) == _encode(config) and len(derived) == len(layers) + 1,
                "unexpected PRD image configuration",
            )
            for before, after in zip(layers, derived[:-1], strict=True):
                check(
                    hashlib.file_digest(src.extractfile(before), "sha256").digest()
                    == hashlib.file_digest(prd.extractfile(after), "sha256").digest(),
                    "parent layer changed",
                )
            final = prd.extractfile(derived[-1]).read()
            check(
                final == (gzip.compress(overlay, mtime=0) if gz else overlay),
                "overlay changed",
            )
    return {
        "schema": "config-layer/v1",
        "files": [dict(rule) for rule in legacy["files"]],
        "base_rootfs_sha256": _sha(_encode(ids)),
        "runtime_sha256": _sha(_encode(base["config"])),
        "layer_sha256": _sha(overlay),
    }
