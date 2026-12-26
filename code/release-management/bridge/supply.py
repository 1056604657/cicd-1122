"""Collect on the quarantine runner. Import/sign on the isolated registry runner."""

from datetime import datetime
import hashlib
import os
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from http_api import GitLab, check, load_json, sonar
from approval import fingerprint
from security import assess
from settings import repository as repository, validate_config as validate_config

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handoff import FILES, inspect

STAGES = {
    "verify": "verify",
    "source-security": "verify",
    "quality": "quality",
    "package": "package",
    "image-security": "inspect",
    "candidate": "candidate",
}
REQUIRED = set(STAGES)


def run(*args, timeout=240):
    return subprocess.check_output(args, timeout=timeout, text=True).strip()


def verify_controls(c, meta):
    check(meta["policy"] == fingerprint(c), "configuration changed since scan")
    check_db_age(c, meta["db_updated"])
    check(assess(c, meta) == meta["security"], "candidate evidence changed")


def release_controls(c, meta, tested):
    return assess(c, meta, tested)


def evidence_window(c, meta, release, deadline):
    check(
        deadline <= meta["db_updated"] + c["security"]["db_max_age_seconds"],
        "database expires during requested window",
    )
    for task in c["security"]["tasks"]:
        reports = meta["security"] if task["phase"] == "candidate" else release
        proof = reports[task["name"]]
        check(
            deadline
            < min(proof["expires_at"], proof["finished_at"] + task["max_age_seconds"]),
            "security report expires during requested window",
        )


def check_db_age(c, updated):
    check(
        type(updated) is int
        and 0 <= time.time() - updated <= c["security"]["db_max_age_seconds"],
        "vulnerability database stale",
    )


def rescan(c, archive):
    # Isolated empty cache. Trivy may only fetch its approved internal OCI databases.
    # Force explicit configs and never print findings (some contain secrets) to CI.
    with tempfile.TemporaryDirectory() as temp:
        return scan_with_cache(c, archive, Path(temp))


def scan_with_cache(c, archive, cache, *, offline=False):
    # offline=True is for local regression using preloaded, age-checked database files.
    config = cache / "empty.yaml"
    config.write_text("{}\n")
    args = [
        "trivy",
        "image",
        "--cache-dir",
        str(cache),
        "--config",
        str(config),
        "--secret-config",
        str(config),
        "--offline-scan",
        "--disable-telemetry",
        "--skip-version-check",
        "--skip-check-update",
        "--skip-vex-repo-update",
        "--db-repository",
        "ccr.example.invalid/platform/trivy-db:2",
        "--java-db-repository",
        "ccr.example.invalid/platform/trivy-java-db:1",
        "--scanners",
        "vuln,secret",
        "--image-config-scanners",
        "secret",
        "--ignorefile",
        "/dev/null",
        "--severity",
        "CRITICAL,HIGH",
        "--exit-code",
        "1",
        "--format",
        "json",
        "--output",
        str(cache / "rescan.json"),
        "--input",
        str(archive),
    ]
    if offline:
        args += ["--skip-db-update", "--skip-java-db-update"]
    check(
        not any(k.startswith("TRIVY_") for k in os.environ),
        "use the scoped registry credential helper instead of scanner overrides",
    )
    run(*args, timeout=900)
    report = load_json((cache / "rescan.json").read_bytes())
    check(
        report["SchemaVersion"] == 2
        and report["ArtifactType"] == "container_image"
        and report["Results"],
        "independent scan unavailable",
    )
    # UpdatedAt is upstream publication time, not the internal mirror download time.
    info = load_json((cache / "db/metadata.json").read_bytes())
    timestamp = datetime.fromisoformat(info["UpdatedAt"])
    check(
        info["Version"] == 2 and timestamp.tzinfo is not None, "Trivy database metadata"
    )
    updated = int(timestamp.timestamp())
    check_db_age(c, updated)
    return updated


def source(c, api, number):
    check(type(number) is int and number > 0, "pipeline id")
    project = api("")
    check(
        project["id"] == c["source_id"]
        and project["default_branch"] == "main"
        and project["ci_config_path"] == c["ci_config_path"],
        "untrusted CI entry",
    )
    prefix = "/pipelines/" + str(number)
    pipeline = api(prefix)
    check(
        pipeline["id"] == number
        and pipeline["project_id"] == c["source_id"]
        and pipeline["ref"] == "main"
        and pipeline["source"] in ("web", "push")
        and pipeline["status"] == "success",
        "pipeline",
    )
    sha = pipeline["sha"]
    check(re.fullmatch("[a-f0-9]{40}", sha), "revision")
    jobs = api(prefix + "/jobs?per_page=100&include_retried=false")
    check(
        len(jobs) == len(REQUIRED) and {j["name"] for j in jobs} == REQUIRED, "job set"
    )
    check(len(set(j["id"] for j in jobs)) == len(jobs), "duplicate job id")
    for job in jobs:
        check(
            type(job["id"]) is int
            and job["id"] > 0
            and job["tag"] is False
            and job["ref"] == "main"
            and job["stage"] == STAGES[job["name"]]
            and job["status"] == "success"
            and job["allow_failure"] is False
            and job["pipeline"]["id"] == number
            and job["pipeline"]["project_id"] == c["source_id"]
            and job["commit"]["id"] == sha,
            "job provenance",
        )
        pool = "analysis_runners" if job["name"] == "quality" else "build_runners"
        check(job["runner"]["id"] in c[pool], "unknown runner")
    return {
        "pipeline": number,
        "project": c["source_id"],
        "sha": sha,
        "jobs": {j["name"]: j["id"] for j in jobs},
    }


def download(api, job, name, dest):
    api(
        f"/jobs/{job}/artifacts/{name}",
        output=dest,
        limit=1024**3 if name == "bundle.tar" else 32 * 1024**2,
    )


def collect(c, folder):
    api = GitLab(c["gitlab"], c["source_id"], "SOURCE_READ")
    latest = api("/pipelines?ref=main&per_page=1&order_by=id&sort=desc")[0]
    meta = source(c, api, latest["id"])
    branch = api("/repository/branches/main")
    check(
        branch["protected"] is True and branch["commit"]["id"] == meta["sha"],
        "stale branch",
    )
    folder.mkdir(mode=0o700, exist_ok=False)
    (folder / ".scannerwork").mkdir()
    for name in sorted(FILES | {"source.ref", "evidence.sha256"}):
        download(api, meta["jobs"]["candidate"], name, folder / name)
    proof = inspect(folder, str(c["source_id"]), str(meta["pipeline"]), meta["sha"])
    # Compare independently retrieved job artifacts with the candidate copy.
    originals = {
        "bundle.sha256": "package",
        "source.json": "source-security",
        "scan.json": "image-security",
        "sbom.cdx.json": "image-security",
        ".scannerwork/report-task.txt": "quality",
    }
    with tempfile.TemporaryDirectory() as work:
        for i, (name, job) in enumerate(originals.items()):
            path = Path(work) / str(i)
            download(api, meta["jobs"][job], name, path)
            if job == "package":
                check(
                    path.read_text().split() == [proof["archive_sha256"], "bundle.tar"],
                    "package mismatch",
                )
            else:
                check(
                    path.read_bytes() == (folder / name).read_bytes(),
                    "artifact mismatch",
                )
    sonar(c, proof["analysis"], meta["sha"])
    updated = rescan(c, folder / "bundle.tar")
    meta.update(
        policy=fingerprint(c),
        db_updated=updated,
        evidence=proof["reports"],
        archive=proof["archive_sha256"],
        analysis=proof["analysis"],
        checked=int(time.time()),
    )
    meta["digest"] = image_check(meta, folder / "bundle.tar")
    meta["security"] = assess(c, meta)
    Path("receipt.json").write_text(json.dumps(meta))
    (folder / "receipt.json").write_text(json.dumps(meta))


def image_check(meta, archive):
    with archive.open("rb") as f:
        check(
            hashlib.file_digest(f, "sha256").hexdigest() == meta["archive"],
            "archive changed",
        )
    digest = run("crane", "digest", "--tarball", str(archive))
    check(re.fullmatch("sha256:[a-f0-9]{64}", digest), "manifest digest")
    return digest


def repo_tag(c, meta):
    check(
        type(meta["pipeline"]) is int and meta["pipeline"] > 0,
        "invalid source pipeline",
    )
    return repository(c) + ":candidate-" + str(meta["pipeline"])


def strict_policy(c):
    # One isolated Notation profile per service, no matching fallback or overrides.
    store = c["notation_store"]
    identity = c["notation_identity"]
    check(
        re.fullmatch(r"ca:[A-Za-z0-9_.-]+", store)
        and identity.startswith("x509.subject: ")
        and "*" not in identity,
        "pinned signer required",
    )
    policy = load_json(run("notation", "policy", "show"))
    (rule,) = policy["trustPolicies"]
    check(
        policy["version"] == "1.0"
        and set(policy) == {"version", "trustPolicies"}
        and set(rule)
        == {
            "name",
            "registryScopes",
            "signatureVerification",
            "trustStores",
            "trustedIdentities",
        }
        and rule["registryScopes"] == [repository(c)]
        and rule["signatureVerification"] == {"level": "strict"}
        and rule["trustStores"] == [store]
        and rule["trustedIdentities"] == [identity],
        "untrusted Notation policy",
    )


def verify(c, meta):
    digest = meta["digest"]
    check(re.fullmatch("sha256:[a-f0-9]{64}", digest), "digest")
    image = repository(c) + "@" + digest
    check(run("crane", "digest", repo_tag(c, meta)) == digest, "candidate tag moved")
    check(run("crane", "digest", image) == digest, "registry mismatch")
    strict_policy(c)
    run("notation", "verify", image)
    return image


def publish(c, folder):
    meta = load_json((folder / "receipt.json").read_text())
    check(
        meta["project"] == c["source_id"]
        and meta["policy"] == fingerprint(c)
        and 0 <= time.time() - meta["checked"] <= 3600,
        "stale handoff",
    )
    check(type(meta["pipeline"]) is int and meta["pipeline"] > 0, "pipeline id")
    archive = folder / "bundle.tar"
    digest = image_check(meta, archive)
    check(digest == meta["digest"], "manifest changed after scan")
    repo = repository(c)
    tag = repo + ":candidate-" + str(meta["pipeline"])
    with tempfile.TemporaryDirectory() as work:
        refs = Path(work) / "pushed"
        run("crane", "push", str(archive), tag, "--image-refs", str(refs))
        check(refs.read_text().strip() == repo + "@" + digest, "pushed digest mismatch")
    check(run("crane", "digest", tag) == digest, "tag moved")
    return meta


def sign(c, meta, uploaded):
    check(meta == uploaded and meta["project"] == c["source_id"], "untrusted upload")
    check(meta["policy"] == fingerprint(c), "signing policy changed")
    check_db_age(c, meta["db_updated"])
    check(0 <= time.time() - meta["checked"] <= 3600, "expired handoff")
    check(re.fullmatch("sha256:[a-f0-9]{64}", meta["digest"]), "digest")
    repo = repository(c)
    image = repo + "@" + meta["digest"]
    check(
        run("crane", "digest", repo + ":candidate-" + str(meta["pipeline"]))
        == meta["digest"],
        "tag changed",
    )
    config = load_json(run("crane", "config", image))
    check(
        config.get("os") == "linux"
        and config.get("architecture") == "amd64"
        and config["config"].get("User") == "10001:10001"
        and config["config"]["Labels"].get("org.opencontainers.image.revision")
        == meta["sha"],
        "unexpected platform, runtime user or revision",
    )
    strict_policy(c)
    run("notation", "sign", "--key", c["signing_key"], image)
    verify(c, meta)
    return meta
