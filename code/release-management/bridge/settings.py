"""Validate trusted per-service registrations before starting *any* worker.

Run on the complete department-owned catalog before rollout:
  python3 bridge/settings.py services/*.json
Do not source this file or any parameters from a supplier pipeline.
"""

import argparse
import re
from pathlib import Path
from urllib.parse import urlsplit

from http_api import check, load_json
from security import require_isolated_test, validate_security

ID = r"[a-z](?:[a-z0-9-]*[a-z0-9])?"
HOST = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*"
ENVS = {"stg", "prd"}


def host(value):
    check(re.fullmatch(HOST + r"(?::[0-9]{1,5})?", value), "host")
    parsed = urlsplit("https://" + value)
    check(
        parsed.port != 0 and not parsed.hostname.endswith(".invalid"),
        "replace placeholder host",
    )
    return value


def endpoint(value):
    check(
        re.fullmatch(r"https://[a-z0-9.:-]+(?:/[A-Za-z0-9._-]+)*", value),
        "expected explicit HTTPS endpoint without credentials or query",
    )
    parsed = urlsplit(value)
    host(parsed.netloc)
    check(not {"..", "."}.intersection(parsed.path.split("/")), "endpoint path")
    return value


def repository(c):
    # One trusted registration binds one application image repository.
    registry = c["registry"]
    check(
        re.fullmatch(
            HOST + r"(?::[0-9]{1,5})?/[a-z0-9][a-z0-9_-]*(?:/[a-z0-9][a-z0-9_-]*)*",
            registry,
        ),
        "registry",
    )
    check(urlsplit("https://" + registry).port != 0, "port")
    check(re.fullmatch(ID, c["service"]) and len(c["service"]) <= 30, "service name")
    return registry + "/" + c["service"]


def validate_config(c):
    # Closed schema catches misspelled controls, especially optional security tasks.
    fields = set(
        (
            "enabled project service clusters namespaces gitlab gitops registry notation_store "
            "notation_identity signing_key sonar ci_config_path source_id requests_id control_id bot_id "
            "build_runners analysis_runners supplier_ids pm_ids rule policy_revision contexts "
            "management admission_url admission_ca_sha256 argo_prd_user argo_server smoke "
            "max_age_seconds observe_seconds notifications security"
        ).split()
    )
    if "legacy" in c:
        fields.add("legacy")
    check(set(c) == fields, "unknown or missing service settings")
    check(
        c["enabled"] is True and type(c["notifications"]) is bool,
        "registration disabled",
    )
    check(
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", c["policy_revision"])
        and c["policy_revision"] != "replace-before-lab",
        "policy revision",
    )
    project = c["project"]
    check(re.fullmatch(ID, project) and len(project) <= 30, "project")
    image = repository(c)
    host(image.split("/")[0])
    check(len(f"{project}-prd-{c['service']}") <= 63, "Argo application name")
    for field in ("source_id", "requests_id", "control_id", "bot_id"):
        check(type(c[field]) is int and c[field] > 0, field)
    check(
        len({c["source_id"], c["requests_id"], c["control_id"]}) == 3,
        "separate control/requests projects",
    )
    for field in ("build_runners", "analysis_runners", "supplier_ids", "pm_ids"):
        ids = c[field]
        check(
            type(ids) is list
            and ids
            and all(type(n) is int and n > 0 for n in ids)
            and len(ids) == len(set(ids)),
            field,
        )
    check(set(c["build_runners"]).isdisjoint(c["analysis_runners"]), "runner isolation")
    check(
        set(c["supplier_ids"]).isdisjoint(c["pm_ids"])
        and c["bot_id"] not in c["supplier_ids"] + c["pm_ids"],
        "role separation",
    )
    check(
        re.fullmatch(
            r"[a-zA-Z0-9_-]+\.yml@(?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_-]+:[a-zA-Z0-9_][a-zA-Z0-9_.-]*",
            c["ci_config_path"],
        )
        and c["ci_config_path"].split(":")[-1] not in {"main", "master", "latest"},
        "versioned external CI required",
    )
    check(isinstance(c["rule"], str) and c["rule"].strip(), "approval rule")
    check(
        endpoint(c["gitops"]).startswith(endpoint(c["gitlab"]) + "/")
        and c["gitops"].endswith(".git"),
        "GitOps origin",
    )
    endpoint(c["sonar"])
    host(c["argo_server"])
    check(
        urlsplit(endpoint(c["admission_url"])).path == "/validate"
        and re.fullmatch("[0-9a-f]{64}", c["admission_ca_sha256"]),
        "admission pin",
    )
    for key in ("clusters", "namespaces", "contexts", "management", "smoke"):
        values = c[key]
        check(
            set(values) == ENVS and values["stg"] != values["prd"],
            "independent targets: " + key,
        )
        for value in values.values():
            if key == "smoke":
                endpoint(value)
            elif key in ("clusters", "namespaces"):
                check(
                    re.fullmatch(ID, value)
                    and len(value) <= (48 if key == "namespaces" else 63),
                    key,
                )
                if key == "namespaces":
                    check(
                        value not in {"default", "argocd", "delivery-system"}
                        and not value.startswith("kube-"),
                        "reserved namespace",
                    )
            else:
                check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9:._@/-]{0,240}", value), key)
    check(
        c["argo_prd_user"]
        == "system:serviceaccount:argocd:" + c["namespaces"]["prd"] + "-sync",
        "sync account",
    )
    check(
        re.fullmatch(r"ca:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", c["notation_store"])
        and re.fullmatch(r"x509\.subject: [^*\r\n]+", c["notation_identity"])
        and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", c["signing_key"]),
        "signer",
    )
    check(
        type(c["observe_seconds"]) is int
        and 0 < c["observe_seconds"] <= 240
        and type(c["max_age_seconds"]) is int
        and 0 < c["max_age_seconds"] <= 604800,
        "invalid limits",
    )
    validate_security(c["security"], endpoint)
    if "legacy" in c:
        from pair import validate

        validate(c["legacy"])
        require_isolated_test(c["security"])


def validate_catalog(registrations):
    # Shared controllers must never accept overlapping claims. Include all active
    # registrations in this offline preflight; never share mutable state directories.
    seen = set()
    clusters = {}
    git_projects = {}
    runners = {}
    staff = set()
    suppliers = set()
    check(registrations, "empty catalog")
    for c in registrations:
        validate_config(c)
        staff.update((c["gitlab"], uid) for uid in c["pm_ids"] + [c["bot_id"]])
        suppliers.update((c["gitlab"], uid) for uid in c["supplier_ids"])
        for key in ("source_id", "requests_id", "control_id"):
            identity = (c["gitlab"], c[key])
            purpose = (key, c["project"])
            check(
                git_projects.setdefault(identity, purpose) == purpose,
                "project ID used in incompatible roles",
            )
        for key in ("build_runners", "analysis_runners"):
            for runner in c[key]:
                check(
                    runners.setdefault((c["gitlab"], runner), key) == key,
                    "runner used in incompatible roles",
                )
        claims = [
            ("controller", c["gitlab"], c["control_id"]),
            ("service", c["project"], c["service"]),
            ("repository", repository(c)),
            ("source", c["gitlab"], c["source_id"]),
            ("gate", c["admission_url"]),
        ]
        for env in ENVS:
            cluster = c["clusters"][env]
            check(
                clusters.setdefault(cluster, (c["project"], env))
                == (c["project"], env),
                "cluster reused across projects/environments",
            )
            claims.extend(
                [
                    ("target", cluster, c["namespaces"][env]),
                    ("probe", c["smoke"][env]),
                    ("application", f"{c['project']}-{env}-{c['service']}"),
                ]
            )
        for key in claims:
            check(key not in seen, "overlapping registration: " + key[0])
            seen.add(key)
    check(staff.isdisjoint(suppliers), "supplier also registered as staff")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    validate_catalog([load_json(f.read_text()) for f in args.files])
    print("Validated service registrations:", len(args.files))
