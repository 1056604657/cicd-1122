"""Check an already authenticated GitLab artifact set in an isolated quarantine job.

This checks consistency only. Caller must compare to trusted GitLab and scanner records.
Never run supplier code here. Do not mount registry or cluster credentials.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

from gate import require
from bridge.http_api import load_json

FILES = {
    "bundle.tar",
    "source.json",
    "scan.json",
    "sbom.cdx.json",
    ".scannerwork/report-task.txt",
}


def inspect(folder, project, pipeline, source):
    def checked(name):
        p = folder / name
        require(p.resolve() == p.absolute() and p.is_file(), "not a regular input")
        limit = 1024**3 if name == "bundle.tar" else 32 * 1024**2
        require(0 < p.stat().st_size <= limit, "artifact size")
        return p

    require(
        project.isdecimal()
        and pipeline.isdecimal()
        and re.fullmatch("[a-f0-9]{40}", source),
        "IDs",
    )
    require(
        checked("source.ref").read_text().splitlines() == [project, pipeline, source],
        "origin",
    )
    sums = {}
    for line in checked("evidence.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        require(name in FILES and name not in sums, "unexpected artifact")
        with checked(name).open("rb") as f:
            require(
                hashlib.file_digest(f, "sha256").hexdigest() == digest,
                "artifact changed",
            )
        sums[name] = digest
    require(sums.keys() == FILES, "missing artifact")
    for report, kind in (
        ("scan.json", "container_image"),
        ("source.json", "filesystem"),
    ):
        data = load_json(checked(report).read_bytes())
        require(
            data.get("SchemaVersion") == 2
            and data.get("ArtifactType") == kind
            and isinstance(data.get("Results"), list)
            and data["Results"],
            "invalid scan report",
        )
        for item in data["Results"]:
            require(
                isinstance(item, dict)
                and isinstance(item.get("Target"), str)
                and item["Target"].strip()
                and not item.get("MisconfSummary", {}).get("Failures"),
                "invalid scan target",
            )
            for key in ("Secrets", "Vulnerabilities"):
                findings = item.get(key, [])
                require(isinstance(findings, list), "invalid findings")
                for finding in findings:
                    require(
                        finding.get("Severity") in ("LOW", "MEDIUM", "UNKNOWN"),
                        "blocking or malformed finding",
                    )
    sbom = load_json(checked("sbom.cdx.json").read_bytes())
    require(
        sbom.get("bomFormat") == "CycloneDX"
        and isinstance(sbom.get("components"), list)
        and sbom["components"]
        and all(
            isinstance(x, dict) and x.get("type") and x.get("name")
            for x in sbom["components"]
        ),
        "invalid SBOM",
    )
    meta = {}
    for line in checked(".scannerwork/report-task.txt").read_text().splitlines():
        key, value = line.split("=", 1)
        require(key and key not in meta, "ambiguous analysis identity")
        meta[key] = value
    require(
        meta["projectKey"] == "lab-" + project and meta["ceTaskId"], "analysis identity"
    )
    return {
        "archive_sha256": sums["bundle.tar"],
        "reports": {
            name: value for name, value in sums.items() if name != "bundle.tar"
        },
        "analysis": meta["ceTaskId"],
        "status": "consistent_only",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("project_id")
    parser.add_argument("pipeline_id")
    parser.add_argument("source_sha")
    args = parser.parse_args()
    print(
        json.dumps(
            inspect(
                args.folder.resolve(),
                args.project_id,
                args.pipeline_id,
                args.source_sha,
            )
        )
    )
