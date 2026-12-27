"""Mandatory security checks beyond the built-in scanners (security.example.json).

Only the department approves a gateway and its provider/task mapping. Either an
internal scanner or a contractor's isolated job can publish to it. The gateway
must authenticate the producer, verify provenance and return immutable results;
a supplier-controlled file, command or callback URL is never an authority.

Read-only HTTPS contract: GET {gateway}/v1/results/{source_id}/{pipeline}/
{phase}/{task}/{digest_hex} with a service-scoped SECURITY_READ token.
JSON responses have exactly the fields validated below. Times are UTC Unix
seconds. Adapters translate the native tool verdict, store raw reports privately
and return the report ID + SHA256. The controller never executes vendor code.

For legacy services, release reports for the derived image must identify
digest=PRD digest and stg_digest=the tested image digest in subject, plus
the original STG revision/cluster/snapshot. Only the approved security
platform runs isolated-production-test, in an environment without access
to real production endpoints or credentials.
"""

import os
import re
import time

from http_api import call, check
from approval import fingerprint


ISOLATED_TEST = "isolated-production-test"


def require_isolated_test(policy):
    check(
        policy["mode"] == "integrated"
        and any(
            t["name"] == ISOLATED_TEST and t["phase"] == "release"
            for t in policy["tasks"]
        ),
        "legacy packaging requires an isolated production test",
    )


def validate_security(policy, endpoint):
    check(
        set(policy) == {"mode", "gateway", "tasks", "db_max_age_seconds"},
        "security policy",
    )
    age = policy["db_max_age_seconds"]
    check(type(age) is int and 0 < age <= 7 * 86400, "vulnerability DB limit")
    tasks = policy["tasks"]
    check(type(tasks) is list and len(tasks) <= 12, "security tasks")
    if policy["mode"] == "builtin":
        check(tasks == [] and policy["gateway"] == "", "unapplied security policy")
        return
    check(policy["mode"] == "integrated" and tasks, "required security tasks")
    endpoint(policy["gateway"])
    names = set()
    for task in tasks:
        check(
            set(task) == {"name", "phase", "provider", "max_age_seconds"},
            "security task schema",
        )
        check(
            all(
                re.fullmatch("[a-z][a-z0-9-]{0,47}", task[k])
                for k in ("name", "provider")
            )
            and task["name"] not in names,
            "security task name/provider",
        )
        names.add(task["name"])
        check(task["phase"] in ("candidate", "release"), "security phase")
        check(
            type(task["max_age_seconds"]) is int
            and 0 < task["max_age_seconds"] <= 604800,
            "report lifetime",
        )


def subject(c, meta, tested):
    check(
        type(meta["project"]) is int
        and meta["project"] == c["source_id"]
        and type(meta["pipeline"]) is int
        and meta["pipeline"] > 0
        and re.fullmatch("[a-f0-9]{40}", meta["sha"])
        and re.fullmatch("sha256:[a-f0-9]{64}", meta["digest"]),
        "security subject",
    )
    identity = dict(
        project=c["project"],
        service=c["service"],
        source_id=c["source_id"],
        pipeline=meta["pipeline"],
        commit=meta["sha"],
        digest=meta["digest"],
        policy_revision=c["policy_revision"],
    )
    stg_digest = meta["digest"]
    if "stg_digest" in meta:
        stg_digest = meta["stg_digest"]
        check(
            "legacy" in c
            and stg_digest != meta["digest"]
            and re.fullmatch("sha256:[a-f0-9]{64}", stg_digest),
            "invalid parent digest",
        )
        identity["stg_digest"] = stg_digest
    if tested is not None:
        check(
            tested["service"] == c["service"]
            and tested["environment"] == "stg"
            and tested["image"] == c["registry"] + "/" + c["service"] + "@" + stg_digest
            and re.fullmatch("[a-f0-9]{64}", tested["snapshot"]),
            "wrong STG assessment",
        )
        check(re.fullmatch("[a-f0-9]{40}", tested["revision"]), "invalid STG revision")
        identity.update(
            stg_snapshot=tested["snapshot"],
            stg_cluster=c["clusters"]["stg"],
            stg_revision=tested["revision"],
        )
    return identity


def assess(c, meta, tested=None):
    """Fail closed on missing, pending, unavailable, expired or unbound evidence."""
    phase = "release" if tested is not None else "candidate"
    expected = subject(c, meta, tested)
    policy = c["security"]
    results = {}
    for task in policy["tasks"]:
        if task["phase"] != phase:
            continue
        name = task["name"]
        if "legacy" in c and name == ISOLATED_TEST and "stg_digest" not in meta:
            # This particular task runs only on the derived production digest.
            continue
        url = (
            f"{policy['gateway']}/v1/results/{meta['project']}/{meta['pipeline']}/"
            f"{phase}/{name}/{meta['digest'][7:]}"
        )
        token = os.environ["SECURITY_READ"]
        check(token.strip(), "missing security read credential")
        raw = call(url, {"Authorization": "Bearer " + token}, limit=16384)
        check(
            isinstance(raw, dict)
            and set(raw)
            == {
                "schema",
                "phase",
                "task",
                "provider",
                "subject",
                "verdict",
                "report_id",
                "report_sha256",
                "finished_at",
                "expires_at",
            },
            "security evidence schema",
        )
        check(
            raw["schema"] == "security/v1"
            and raw["verdict"] == "pass"
            and raw["phase"] == phase
            and raw["task"] == name
            and raw["provider"] == task["provider"]
            and fingerprint(raw["subject"]) == fingerprint(expected),
            "security evidence mismatch",
        )
        check(
            re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}", raw["report_id"])
            and re.fullmatch("[a-f0-9]{64}", raw["report_sha256"]),
            "report identity",
        )
        now = time.time()
        start, end = raw["finished_at"], raw["expires_at"]
        check(
            type(start) is int
            and type(end) is int
            and 0 < start <= now < end
            and now - start <= task["max_age_seconds"],
            "security evidence expired",
        )
        if tested is not None:
            check(
                start >= tested["verified_at"] >= meta["checked"],
                "assessment predates STG verification",
            )
        results[name] = {
            k: raw[k]
            for k in (
                "provider",
                "report_id",
                "report_sha256",
                "finished_at",
                "expires_at",
            )
        }
    return results
