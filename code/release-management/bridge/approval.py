"""One supplier Issue -> one bot-created immutable release MR -> one project PM."""

import base64
import hashlib
import json
import re
from datetime import UTC, date, datetime
from urllib.parse import quote

from http_api import check, load_json


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def fingerprint(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()


def utc(value):
    check(
        isinstance(value, str)
        and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value, re.ASCII),
        "UTC timestamp",
    )
    return int(datetime.fromisoformat(value).timestamp())


def member(api, uid, minimum=30):
    check(type(uid) is int and uid > 0, "invalid user")
    user = api(f"/members/all/{uid}")
    expiry = user.get("expires_at")
    check(
        user["id"] == uid
        and user["state"] == "active"
        and user.get("membership_state", "active") == "active"
        and user.get("bot", False) is False
        and (expiry is None or date.fromisoformat(expiry) > datetime.now(UTC).date())
        and user["access_level"] >= minimum,
        "membership",
    )


def intent(c, api, iid):
    check(type(iid) is int and iid > 0, "issue")
    raw = api("/issues/" + str(iid))
    author = raw["author"]["id"]
    check(
        raw["project_id"] == c["source_id"]
        and raw["iid"] == iid
        and raw["state"] == "opened"
        and "release" in raw["labels"]
        and author in c["supplier_ids"],
        "request withdrawn or unauthorized",
    )
    member(api, author)
    try:
        return form_for(raw)
    except (ValueError, TypeError, OverflowError, RecursionError, OSError) as exc:
        raise InvalidRequest("invalid release form") from exc


class InvalidRequest(ValueError):
    """Invalid supplier input is terminal. Transient API errors never are."""


def form_for(raw):
    description = raw["description"]
    check(isinstance(description, str) and len(description) < 4096, "issue size")
    form = load_json(description)
    check(
        isinstance(form, dict)
        and set(form)
        == {
            "pipeline",
            "kind",
            "purpose",
            "impact",
            "start",
            "last_start",
            "acceptance",
            "urgency",
            "scope",
        },
        "application-only schema required",
    )
    check(
        type(form["pipeline"]) is int
        and form["pipeline"] > 0
        and form["scope"] == "application-only",
        "scope",
    )
    check(form["kind"] in ("Normal Release", "Special Release"), "type")
    for field in ("purpose", "impact", "acceptance", "urgency"):
        value = form[field]
        check(
            isinstance(value, str) and value.isprintable() and len(value) <= 512,
            "invalid field",
        )
        if field != "urgency" or form["kind"] == "Special Release":
            check(value.strip(), "empty field")
    check(utc(form["start"]) < utc(form["last_start"]), "window")
    return dict(
        form, author=raw["author"]["id"], iid=raw["iid"], updated=raw["updated_at"]
    )


class Review:
    def __init__(self, c, api):
        self.c = c
        self.api = api

    def open(self, plan):
        head = self.api("/repository/branches/main")
        check(head["protected"] is True, "unprotected main")
        base = head["commit"]["id"]
        rid = plan["id"]
        branch = "release/" + rid
        file = f"requests/{rid}.json"
        commit = self.api(
            "/repository/commits",
            "POST",
            {
                "branch": branch,
                "start_sha": base,
                "commit_message": "Release " + rid,
                "actions": [
                    {"action": "create", "file_path": file, "content": encode(plan)}
                ],
            },
        )
        check(commit["parent_ids"] == [base], "unexpected parent")
        mr = self.api(
            "/merge_requests",
            "POST",
            {
                "source_branch": branch,
                "target_branch": "main",
                "title": plan["request"]["kind"] + " " + rid,
                "description": (
                    "仅授权恢复本服务的上一生产快照。请确认故障单、数据兼容性、目标摘要及截止时间，批准后由部门运维手动执行。"
                    if plan["request"].get("scope") == "application-rollback"
                    else "请在 Changes 核对完整清单。一次批准授权在指定时段自动执行。关闭原 Issue 可撤回未执行步骤。"
                ),
                "remove_source_branch": False,
                "squash": False,
            },
        )
        return dict(
            iid=mr["iid"],
            sha=commit["id"],
            base=base,
            branch=branch,
            path=file,
            plan=fingerprint(plan),
        )

    def approved(self, ref, plan, merged=False):
        api = self.api
        request = plan["request"]
        if request.get("scope") == "application-rollback":
            check(
                type(request["control_pipeline"]) is int
                and request["control_pipeline"] > 0
                and type(request["iid"]) is int
                and request["iid"] > 0,
                "invalid rollback identifiers",
            )
            rid = f"{self.c['service']}-rollback-{request['iid']}-{request['control_pipeline']}"
        else:
            rid = self.c["service"] + "-issue-" + str(request["iid"])
        check(
            fingerprint(plan) == ref["plan"]
            and plan["id"] == rid
            and ref["branch"] == "release/" + rid
            and ref["path"] == f"requests/{rid}.json"
            and type(ref["iid"]) is int
            and ref["iid"] > 0
            and re.fullmatch("[a-f0-9]{40}", ref["sha"])
            and re.fullmatch("[a-f0-9]{40}", ref["base"]),
            "plan or reference changed",
        )
        url = "/merge_requests/" + str(ref["iid"])
        mr = api(url)
        check(
            mr["iid"] == ref["iid"]
            and mr["state"] == ("merged" if merged else "opened")
            and mr["author"]["id"] == self.c["bot_id"]
            and mr["sha"] == ref["sha"]
            and mr["source_project_id"]
            == mr["target_project_id"]
            == self.c["requests_id"]
            and mr["source_branch"] == ref["branch"]
            and mr["target_branch"] == "main"
            and not mr.get("draft")
            and not mr.get("merge_when_pipeline_succeeds")
            and not mr.get("squash"),
            "MR identity or revision changed",
        )
        versions = api(url + "/versions")
        check(
            len(versions) == 1
            and versions[0]["head_commit_sha"] == ref["sha"]
            and versions[0]["base_commit_sha"] == ref["base"],
            "MR history changed",
        )
        branch = api("/repository/branches/main")
        check(branch["protected"] is True, "unprotected target")
        current = branch["commit"]["id"]
        if not merged:
            check(current == ref["base"], "target advanced")
            diff = api(url + "/diffs")
            check(
                len(diff) == 1
                and diff[0]["new_file"] is True
                and not diff[0].get("collapsed")
                and not diff[0].get("too_large")
                and diff[0]["new_path"] == ref["path"],
                "MR scope",
            )
            self.file_matches(ref, plan, ref["sha"])
        else:
            check(
                (mr.get("merge_user") or mr["merged_by"])["id"] == self.c["bot_id"],
                "unexpected merger",
            )
            # Merge API's sha argument pins only the source. Also bind the
            # actual destination parent in case main moved during the merge.
            merge_sha = mr["merge_commit_sha"]
            check(re.fullmatch("[a-f0-9]{40}", merge_sha), "merge SHA")
            commit = api("/repository/commits/" + merge_sha)
            check(
                commit["id"] == merge_sha
                and commit["parent_ids"] == [ref["base"], ref["sha"]],
                "unexpected merge ancestry",
            )
            self.file_matches(ref, plan, merge_sha)
            if current != merge_sha:
                self.file_matches(ref, plan, "main")
        pipeline = mr.get("head_pipeline")
        if not pipeline or pipeline["status"] != "success":
            check(not merged, "request checks no longer passing")
            return None
        check(
            pipeline["sha"] == ref["sha"]
            and pipeline["project_id"] == self.c["requests_id"]
            and pipeline["source"] == "merge_request_event",
            "request pipeline identity",
        )
        rules = api(url + "/approval_state")
        check(rules["approval_rules_overwritten"] is False, "modified approval rules")
        (rule,) = [r for r in rules["rules"] if r["name"] == self.c["rule"]]
        check(
            type(rule["approvals_required"]) is int
            and rule["approvals_required"] == 1
            and rule.get("rule_type", "regular") == "regular",
            "approval rule",
        )
        if not rule["approved"] and not merged:
            return None
        check(rule["approved"] is True, "approval absent")
        eligible = set(self.c["pm_ids"]) - set(self.c["supplier_ids"])
        eligible -= {plan["request"]["author"], self.c["bot_id"]}
        if "eligible_approvers" in rule:
            eligible.intersection_update(u["id"] for u in rule["eligible_approvers"])
        voters = {u["id"] for u in rule["approved_by"]} & eligible
        check(voters, "no authorized PM")
        pm = min(voters)
        member(api, pm)
        return pm

    def file_matches(self, ref, plan, revision):
        result = self.api(
            "/repository/files/" + quote(ref["path"], safe="") + "?ref=" + revision
        )
        check(
            result.get("encoding", "base64") == "base64"
            and result.get("file_path", ref["path"]) == ref["path"]
            and result.get("execute_filemode", False) is False
            and base64.b64decode("".join(result["content"].split()), validate=True)
            == encode(plan).encode(),
            "release file changed",
        )

    def merge(self, ref):
        result = self.api(
            "/merge_requests/" + str(ref["iid"]) + "/merge",
            "PUT",
            {"sha": ref["sha"], "should_remove_source_branch": False, "squash": False},
        )
        check(
            result["state"] == "merged" and result["sha"] == ref["sha"],
            "merge uncertain",
        )
