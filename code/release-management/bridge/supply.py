"""Collect on the quarantine runner. Import/sign on the isolated registry runner."""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from http_api import GitLab, check, sonar

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handoff import FILES, inspect

REQUIRED = {
    "verify",
    "source-security",
    "quality",
    "package",
    "image-security",
    "candidate",
}


def run(*args, timeout=240):
    return subprocess.check_output(args, timeout=timeout, text=True).strip()


def repository(c):
    check(
        re.fullmatch(r"[a-z0-9][a-z0-9.-]*(:[0-9]+)?/[a-z][a-z0-9-]*", c["registry"]),
        "registry",
    )
    check(
        c["service"]
        in ("java-api", "node-api", "python-api", "go-api", "frontend-web"),
        "demo only",
    )
    return c["registry"] + "/" + c["service"]


def source(c, api, number):
    check(type(number) is int and number > 0, "pipeline id")
    project = api("")
    check(
        project["id"] == c["source_id"]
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
    for job in jobs:
        check(
            job["status"] == "success"
            and job["allow_failure"] is False
            and job["pipeline"]["id"] == number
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
    run(
        "trivy",
        "image",
        "--offline-scan",
        "--disable-telemetry",
        "--skip-version-check",
        "--skip-check-update",
        "--db-repository",
        "ccr.example.invalid/platform/trivy-db:2",
        "--java-db-repository",
        "ccr.example.invalid/platform/trivy-java-db:1",
        "--scanners",
        "vuln,secret",
        "--severity",
        "CRITICAL,HIGH",
        "--ignorefile",
        "/dev/null",
        "--exit-code",
        "1",
        "--input",
        str(folder / "bundle.tar"),
        timeout=900,
    )
    meta.update(
        archive=proof["archive_sha256"],
        analysis=proof["analysis"],
        checked=int(time.time()),
    )
    meta["digest"] = image_check(meta, folder / "bundle.tar")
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
    policy = json.loads(run("notation", "policy", "show"))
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
    meta = json.loads((folder / "receipt.json").read_text())
    check(
        meta["project"] == c["source_id"]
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
    check(0 <= time.time() - meta["checked"] <= 3600, "expired handoff")
    check(re.fullmatch("sha256:[a-f0-9]{64}", meta["digest"]), "digest")
    repo = repository(c)
    image = repo + "@" + meta["digest"]
    check(
        run("crane", "digest", repo + ":candidate-" + str(meta["pipeline"]))
        == meta["digest"],
        "tag changed",
    )
    strict_policy(c)
    run("notation", "sign", "--key", c["signing_key"], image)
    verify(c, meta)
    return meta
