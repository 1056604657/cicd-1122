"""Small HTTPS clients. Do not follow redirects with credentials."""

import json
import os
import re
import urllib.parse
import urllib.request


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def load_json(payload):
    """One interpretation only for policy, approvals and signed handoffs."""

    def distinct(pairs):
        result = {}
        for key, value in pairs:
            check(key not in result, "duplicate JSON field")
            result[key] = value
        return result

    def invalid(_):
        raise ValueError("non-finite JSON number")

    return json.loads(payload, object_pairs_hook=distinct, parse_constant=invalid)


class Strict(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(url, headers, method="GET", body=None, output=None, limit=32 * 1024**2):
    u = urllib.parse.urlsplit(url)
    check(
        u.scheme == "https"
        and u.hostname
        and u.username is None
        and u.password is None
        and not u.fragment,
        "https endpoint",
    )
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        url, data, {"Content-Type": "application/json", **headers}, method=method
    )
    # Never route credential-bearing requests through inherited proxy settings.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Strict)
    with opener.open(req, timeout=60) as resp:
        check(200 <= resp.status < 300, "http status")
        if output is not None:
            with output.open("xb") as f:
                while block := resp.read(1024 * 1024):
                    limit -= len(block)
                    check(limit >= 0, "oversize response")
                    f.write(block)
            return
        raw = resp.read(limit + 1)
        check(len(raw) <= limit, "oversize response")
        return load_json(raw) if raw and headers else None


class GitLab:
    def __init__(self, base, project, secret):
        check(type(project) is int and project > 0, "project")
        self.base = f"{base}/api/v4/projects/{project}"
        self.token = os.environ[secret]
        check(self.token.strip(), "missing API credential")

    def __call__(self, path, method="GET", body=None, **options):
        return call(
            self.base + path, {"PRIVATE-TOKEN": self.token}, method, body, **options
        )


def sonar(c, task, sha):
    def get(path):
        return call(
            c["sonar"] + "/api/" + path,
            {"Authorization": "Bearer " + os.environ["SONAR_READ"]},
        )

    check(re.fullmatch(r"[a-zA-Z0-9_-]+", task), "analysis task")
    key = "lab-" + str(c["source_id"])
    item = get("ce/task?id=" + task)["task"]
    check(
        item["componentKey"] == key
        and item["status"] == "SUCCESS"
        and item["id"] == task,
        "analysis failed",
    )
    aid = item["analysisId"]
    check(re.fullmatch(r"[a-zA-Z0-9_-]+", aid), "analysis identifier")
    analyses = get("project_analyses/search?project=" + key + "&ps=100")["analyses"]
    check(
        any(a["key"] == aid and a.get("revision") == sha for a in analyses),
        "Sonar revision mismatch",
    )
    result = get("qualitygates/project_status?analysisId=" + aid)["projectStatus"]
    check(
        result["status"] == "OK"
        and result["conditions"]
        and all(condition["status"] == "OK" for condition in result["conditions"])
        and result.get("ignoredConditions", False) is False,
        "quality gate",
    )


def teams(service, release, status):
    # Workflows webhook. Never forward raw job logs, names or URLs from issues.
    content = {
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            {
                "type": "TextBlock",
                "text": f"{service} · {release} · {status}",
                "wrap": True,
            }
        ],
    }
    call(
        os.environ["TEAMS_WORKFLOW"],
        {},
        "POST",
        {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "content": content,
                }
            ],
        },
        limit=65536,
    )
