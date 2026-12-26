"""One supplier Issue -> one bot-created immutable release MR -> one project PM."""

import base64
import hashlib
import json
import re
from datetime import datetime
from urllib.parse import quote

from http_api import check


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def fingerprint(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()


def utc(value):
    check(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value), "UTC timestamp")
    return int(datetime.fromisoformat(value).timestamp())


def member(api, uid):
    user = api(f"/members/all/{uid}")
    check(
        user["id"] == uid and user["state"] == "active" and user["access_level"] >= 30,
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
    check(len(raw["description"]) < 4096, "issue size")
    form = json.loads(raw["description"])
    check(
        set(form)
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
    check(utc(form["start"]) <= utc(form["last_start"]), "window")
    return dict(form, author=author, iid=iid, updated=raw["updated_at"])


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
                "description": "请在 Changes 核对完整清单。一次批准授权在指定时段自动执行。关闭原 Issue 可撤回未执行步骤。",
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
        check(fingerprint(plan) == ref["plan"], "plan changed")
        url = "/merge_requests/" + str(ref["iid"])
        mr = api(url)
        check(
            mr["state"] == ("merged" if merged else "opened")
            and mr["author"]["id"] == self.c["bot_id"]
            and mr["sha"] == ref["sha"]
            and mr["source_project_id"]
            == mr["target_project_id"]
            == self.c["requests_id"]
            and mr["source_branch"] == ref["branch"]
            and mr["target_branch"] == "main"
            and not mr.get("draft")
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
        if not merged:
            check(
                api("/repository/branches/main")["commit"]["id"] == ref["base"],
                "target advanced",
            )
            diff = api(url + "/diffs")
            check(
                len(diff) == 1
                and diff[0]["new_file"]
                and diff[0]["new_path"] == ref["path"],
                "MR scope",
            )
        else:
            check(
                (mr.get("merge_user") or mr["merged_by"])["id"] == self.c["bot_id"],
                "unexpected merger",
            )
            result = api(
                "/repository/files/" + quote(ref["path"], safe="") + "?ref=main"
            )
            check(
                base64.b64decode(result["content"]).decode() == encode(plan),
                "merged file changed",
            )
        if not merged:
            pipeline = mr.get("head_pipeline")
            if not pipeline or pipeline["status"] != "success":
                return None
            check(pipeline["sha"] == ref["sha"], "request pipeline revision")
        rules = api(url + "/approval_state")
        check(not rules["approval_rules_overwritten"], "modified approval rules")
        (rule,) = [r for r in rules["rules"] if r["name"] == self.c["rule"]]
        check(rule["approvals_required"] == 1, "approval rule")
        if not rule["approved"] and not merged:
            return None
        check(rule["approved"] is True, "approval absent")
        eligible = set(self.c["pm_ids"]) - {plan["request"]["author"], self.c["bot_id"]}
        voters = {u["id"] for u in rule["approved_by"]} & eligible
        check(voters, "no authorized PM")
        pm = min(voters)
        member(api, pm)
        return pm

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
