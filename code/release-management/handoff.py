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
    for report in ("scan.json", "source.json"):
        data = json.loads(checked(report).read_text())
        require(data.get("SchemaVersion") == 2 and data.get("Results"), "empty report")
        for item in data["Results"]:
            for key in ["Secrets", "Vulnerabilities"]:
                for finding in item.get(key, []):
                    require(
                        finding["Severity"] not in ("CRITICAL", "HIGH"),
                        "blocking finding",
                    )
    sbom = json.loads(checked("sbom.cdx.json").read_text())
    require(sbom["bomFormat"] == "CycloneDX" and sbom["components"], "empty SBOM")
    meta = dict(
        line.split("=", 1)
        for line in checked(".scannerwork/report-task.txt").read_text().splitlines()
    )
    require(
        meta["projectKey"] == "lab-" + project and meta["ceTaskId"], "analysis identity"
    )
    return {
        "archive_sha256": sums["bundle.tar"],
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
