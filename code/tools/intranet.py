"""Offline materialization from a clean, trusted copy of code/. No network or in-place edits."""

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
APPS = ("frontend-web", "go-api", "java-api", "node-api", "python-api")
SITE = json.loads((ROOT / "intranet/site.example.json").read_text())
# Templates are owned by the platform. The generator updates pins only after
# verifying the original reviewed scripts and applying deterministic site rewrites.
PINNED = ("verify.sh", "Dockerfile", "Dockerfile.dockerignore")
EXTRA_PINS = {"frontend-web": ("nginx.conf",), "java-api": ("ci-settings.xml",)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate_site(site):
    require(set(site) == set(SITE), "site keys")
    hosts = site["hosts"]
    require(isinstance(hosts, list) and hosts, "no hosts")
    for host in hosts:
        require(
            re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z0-9-]+(:[0-9]{1,5})?", host),
            "use DNS or IPv4",
        )
        name, _, port = host.partition(":")
        require(not name.endswith(".invalid"), "replace example hosts")
        require(
            len(name) <= 253
            and all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in name.split(".")
            )
            and (not port or 1 <= int(port) <= 65535),
            "host or port",
        )
    for key in SITE.keys() - {"hosts"}:
        value = site[key]
        uri = ("https://" if key == "images" else "") + value
        u = urlsplit(uri)
        require(
            uri.startswith("https://")
            and u.netloc in hosts
            and u.hostname
            and re.fullmatch(r"https://[a-z0-9.:-]+/[a-zA-Z0-9._/-]+", uri),
            key + " not allowlisted",
        )
        require(
            "//" not in u.path and not set(u.path.split("/")) & {"..", "."},
            "ambiguous path",
        )
        require(value.endswith("/") == SITE[key].endswith("/"), key + " trailing slash")
        if key == "images":
            require(re.fullmatch(r"/[a-z0-9][a-z0-9._-]*", u.path), "one CCR namespace")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root, site):
    inventory = json.loads((root / "intranet/images.json").read_text())
    refs = set()
    for entry in inventory.values():
        image = entry["internal"]
        require(
            image.startswith(site["images"] + "/")
            and re.fullmatch(r"[^@\s]+@sha256:[0-9a-f]{64}", image)
            and image.split("@")[1] == entry["source"].split("@")[1],
            "image pin",
        )
        refs.add(image)
    files = root / "ci-templates"
    seen = set()
    for p in files.glob("*.yml"):
        for job in yaml.safe_load(p.read_text()).values():
            if not isinstance(job, dict) or "image" not in job:
                continue
            image = job["image"]
            if isinstance(image, dict):
                image = image["name"]
            require(image in refs, "unknown job image " + image)
            seen.add(image)
    for service in APPS:
        folder = root / "demo-projects" / service
        recipe = folder / "Dockerfile"
        pin = (files / (service + ".yml")).read_text()
        for filename in PINNED + EXTRA_PINS.get(service, ()):
            require(
                not (folder / filename).is_symlink()
                and pin.count(digest(folder / filename) + "  " + filename + "\n") == 1,
                service + " changed " + filename,
            )
        image = recipe.read_text().splitlines()[0].removeprefix("FROM ")
        if service == "go-api":
            require(image == "scratch", "Go must use scratch")
        else:
            require(image in refs, "unknown runtime image")
            seen.add(image)
        lock = folder / "package-lock.json"
        if lock.exists():
            data = json.loads(lock.read_text())
            require(
                data.get("lockfileVersion") == 3 and "" in data["packages"], "npm v3"
            )
            for name, pkg in data["packages"].items():
                if not name:
                    continue
                url = pkg.get("resolved", "")
                require(
                    url.startswith(site["npm"])
                    and re.fullmatch(r"[a-zA-Z0-9@_./+-]+", url[len(site["npm"]) :])
                    and not set(urlsplit(url).path.split("/")) & {"..", "."}
                    and not pkg.get("link")
                    and re.fullmatch(
                        r"sha512-[A-Za-z0-9+/]{86}==", pkg.get("integrity", "")
                    ),
                    "npm " + name,
                )
    require(seen == refs, "inventory mismatch")
    for p in (files / "common.yml", root / "release-management/bridge/supply.py"):
        text = p.read_text()
        for db in ("trivy-db:2", "trivy-java-db:1"):
            require(site["images"] + "/" + db in text, "missing internal Trivy source")
    for key, service in (
        ("go", "go-api"),
        ("sumdb", "go-api"),
        ("pypi", "python-api"),
        ("npm", "node-api"),
        ("npm", "frontend-web"),
        ("maven", "java-api"),
    ):
        path = (
            root
            / "demo-projects"
            / service
            / ("ci-settings.xml" if key == "maven" else "verify.sh")
        )
        require(site[key] in path.read_text(), "unbound " + key)


def render(source, site, destination):
    validate_site(site)
    check(source, SITE)
    dest = destination.resolve()
    require(
        source.resolve() not in dest.parents and not dest.exists(),
        "use a new folder outside code",
    )
    # Only use a reviewed clean checkout, never copy a developer's workspace or secrets.
    selected = [
        "ci-templates",
        "demo-projects",
        "release-management",
        "intranet/images.json",
    ]
    replacements = {SITE[k]: site[k] for k in SITE.keys() - {"hosts"}}
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        out = Path(temp)
        for key in selected:
            base = source / key
            for src in [base] if base.is_file() else base.rglob("*"):
                require(not src.is_symlink(), "no links")
                rel = src.relative_to(source)
                if src.is_dir() or "__pycache__" in rel.parts:
                    continue
                require(
                    not set(rel.parts)
                    & {
                        "node_modules",
                        "image",
                        "target",
                        "dist",
                        ".git",
                        ".venv",
                        "coverage",
                        "build",
                    },
                    "use a clean checkout",
                )
                require(
                    not any(
                        part.startswith(".")
                        and part not in {".gitignore", ".gitlab-ci.yml"}
                        for part in rel.parts
                    ),
                    "unexpected hidden file",
                )
                require(
                    src.suffix not in (".key", ".pem", ".p12", ".crt", ".env"),
                    "unexpected credentials",
                )
                text = src.read_text()
                for old, new in replacements.items():
                    text = text.replace(old, new)
                dst = out / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(text)
        for service in APPS:
            path = out / "ci-templates" / (service + ".yml")
            text = path.read_text()
            for name in PINNED + EXTRA_PINS.get(service, ()):
                src = source / "demo-projects" / service / name
                dst = out / "demo-projects" / service / name
                text = text.replace(
                    digest(src) + "  " + name, digest(dst) + "  " + name
                )
            path.write_text(text)
        check(out, site)
        out.rename(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.site and args.out:
        render(ROOT, json.loads(args.site.read_text()), args.out)
        print("Review local files before import:", args.out)
    elif not args.site and not args.out:
        check(ROOT, SITE)
        print("Template pins verified. Example addresses are not deployable.")
    else:
        parser.error("supply both --site and --out")
