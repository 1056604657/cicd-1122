"""Pure decision logic for isolated rehearsals, never a source of authenticated evidence."""

import hashlib
import json
import re


class Denied(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Denied(message)


def fingerprint(value):
    canonical = json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def eligible(plan, policy, now):
    service = plan["service"]
    require(
        plan["project"] == policy["project"] and service in policy["services"], "scope"
    )
    require(
        plan["cluster"] == "cluster-a-prd" and plan["namespace"] == "project-a-prd",
        "target",
    )
    require(plan["type"] in ("Normal Release", "Special Release"), "type")
    require(
        plan["reason"].strip() and plan["impact"].strip(), "missing purpose or impact"
    )
    if plan["type"] == "Special Release":
        require(plan["urgency"].strip(), "missing urgency")
    require(
        plan["start"] <= plan["last_start"] < plan["recover_until"], "invalid interval"
    )
    require(plan["expires"] > now, "expired evidence")
    require(re.fullmatch("[a-f0-9]{40}", plan["source"]), "source")
    require(re.fullmatch("[a-f0-9]{40}", plan["revision"]), "snapshot commit")
    require(re.fullmatch("[a-f0-9]{64}", plan["snapshot"]), "snapshot key")
    prefix = policy["registry"] + "/" + service + "@sha256:"
    for key in ["image", "tested_image"]:
        require(
            re.fullmatch(re.escape(prefix) + "[a-f0-9]{64}", plan[key]),
            "image reference",
        )
    mode = plan["mode"]
    require(mode in policy["modes"], "unregistered build mode")
    if mode == "A":
        require(plan["image"] == plan["tested_image"], "different production image")
    elif mode == "B":
        diff = plan["comparison"]
        require(
            diff["artifact"] == diff["tested_artifact"]
            and re.fullmatch("sha256:[a-f0-9]{64}", diff["artifact"]),
            "business artifact mismatch",
        )
        require(
            diff["only_allowed_config"] is True and diff["isolated_test"] == "pass",
            "unverified packaging",
        )
    else:
        raise Denied("environment-specific compilation not supported")
    checks = plan["checks"]
    require(set(checks) == set(policy["required"]), "required checks")
    for step in policy["required"]:
        result = checks[step]
        if result == "pass":
            continue
        action = plan.get("override", {})
        require(
            result in ("unavailable", "timeout")
            and step in policy["skippable"]
            and action.get("step") == step
            and action.get("operator") in policy["admins"]
            and action.get("run") == plan["run"]
            and action.get("reason", "").strip(),
            "check: " + step,
        )
    if plan["sql"] is not None:
        sql = plan["sql"]
        require(
            sql["reviewer"] in policy["dba"]
            and sql["rehearsed"] is True
            and re.fullmatch("[a-f0-9]{64}", sql["sha256"])
            and sql["database"],
            "DBA review",
        )


def approve(plan, policy, actor, now):
    eligible(plan, policy, now)
    require(now <= plan["last_start"], "late approval")
    require(
        actor in policy["approvers"] and actor != plan["requester"], "approval identity"
    )
    return {
        "by": actor,
        "at": now,
        "plan": fingerprint(plan),
        "policy": fingerprint(policy),
    }


def authorize(plan, policy, approval, state, now):
    """Call under the target lock immediately before each new step."""
    eligible(plan, policy, now)
    require(
        approval["plan"] == fingerprint(plan)
        and approval["policy"] == fingerprint(policy),
        "approval stale",
    )
    require(
        approval["by"] in policy["approvers"] and approval["by"] != plan["requester"],
        "identity",
    )
    require(
        approval["at"] <= now and plan["start"] <= now <= plan["last_start"], "window"
    )
    require(
        state["frozen"] is False
        and state["revoked"] is False
        and state["locked"] is True,
        "stop",
    )
    require(
        state["live"] == plan["baseline"] and state["desired"] == plan["baseline"],
        "baseline",
    )
    require(
        state["registry_image"] == plan["image"]
        and state["render"] == plan["snapshot"],
        "drift",
    )
    require(state["phase"] == "pending", "already started or uncertain")
    if plan["sql"] is not None:
        receipt = state["receipt"]
        if receipt is None:
            return "WAIT_DBA"
        require(
            receipt["by"] in policy["dba"]
            and receipt["release"] == plan["id"]
            and receipt["database"] == plan["sql"]["database"]
            and receipt["sha256"] == plan["sql"]["sha256"]
            and receipt["status"] == "done"
            and max(plan["start"], approval["at"]) <= receipt["at"] <= now,
            "SQL receipt",
        )
    return "SYNC_PINNED_TARGET"


def recovery(plan, policy, approval, state, now):
    require(
        fingerprint(plan) == approval["plan"]
        and fingerprint(policy) == approval["policy"],
        "changed recovery plan",
    )
    require(
        state["phase"] == "failed"
        and state["locked"] is True
        and state["recovery_revoked"] is False
        and state["compatible"] is True,
        "unsafe recovery",
    )
    require(
        approval["at"] <= now <= plan["recover_until"]
        and state["verified_good"] == plan["baseline"]
        and state["desired"] == plan["snapshot"],
        "recovery target",
    )
    return plan["baseline"]
