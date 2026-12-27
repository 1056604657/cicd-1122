"""Read-only AdmissionReview v1 server. Single service, isolated Linux pilot only."""

import argparse
import fcntl
import json
import os
import re
import sqlite3
import ssl
import sys
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import recovery
import supply
from approval import Review, fingerprint, intent, utc
from http_api import GitLab, check, load_json
from objects import compare

API = "admission.k8s.io/v1"
MAX_LEASE = 120


def active(root, service):
    # A different process must still hold the controller's exclusive lease.
    with (root / "admission.lock").open("rb") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            raise ValueError("no active sync")
    for name in ("STOP", "STOP-" + service):
        check(not os.path.lexists(root / name), "frozen")
    uri = (root / "delivery.db").resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        (row,) = db.execute(
            "SELECT id,phase,document FROM releases WHERE phase IN "
            "('syncing','observing','rollback_syncing','rollback_observing')"
        ).fetchall()
        rid, phase, raw = row
        data = load_json(raw)
        rollback = phase.startswith("rollback_")
        check(rollback == ("rollback" in data), "operation type changed")
        plan = data["rollback"]["plan"] if rollback else data["plan"]
        check(
            rollback == (plan["request"]["scope"] == "application-rollback"),
            "operation scope",
        )
        if rollback:
            prior = db.execute(
                "SELECT document FROM releases WHERE id=? AND phase='completed'",
                (plan["previous_release"],),
            ).fetchone()
            check(prior, "previous release missing")
            old = load_json(prior[0])["plan"]
            check(
                fingerprint(old) == plan["previous_plan"]
                and all(
                    old[k] == plan[k]
                    for k in ("target", "tested", "evidence", "rendered", "policy")
                ),
                "unverified rollback plan",
            )
        number = plan["request"]["pipeline"]
        tested = db.execute(
            "SELECT document FROM releases WHERE id=? AND phase='tested'",
            (f"{service}-ci-{number}",),
        ).fetchone()
        check(
            tested
            and load_json(tested[0])
            == dict(
                meta=plan["evidence"], record=plan["tested"], policy=plan["policy"]
            ),
            "STG record",
        )
        check(
            rid == data["plan"]["id"] == f"{service}-issue-{plan['request']['iid']}",
            "release identity",
        )
        return data


def window(c, data, rollback=False):
    now = time.time()
    plan = data["plan"]
    request = plan["request"]
    check(
        utc(request["start"]) <= data["admit_from"] <= now <= utc(request["last_start"])
        and now - data["admit_from"] < MAX_LEASE,
        "expired lease",
    )
    check(
        0
        <= now - (plan["scan"] if rollback else plan["evidence"])["checked"]
        <= c["max_age_seconds"],
        "stale evidence",
    )


def decide(c, root, info, source, requests):
    check(
        c["enabled"] is True and c["policy_revision"] != "replace-before-lab",
        "disabled",
    )
    check(
        info["userInfo"]["username"] == c["argo_prd_user"]
        and re.fullmatch(
            r"system:serviceaccount:[a-z0-9.-]+:[a-z0-9.-]+", c["argo_prd_user"]
        ),
        "wrong actor",
    )
    service = c["service"]
    data = active(root, service)
    rollback = "rollback" in data
    operation = data["rollback"] if rollback else data
    window(c, operation, rollback)
    plan = operation["plan"]
    check(plan["policy"] == fingerprint(c), "policy changed")
    request, meta, ref = plan["request"], plan["evidence"], operation["mr"]
    check(
        ref["path"] == "requests/" + plan["id"] + ".json"
        and ref["branch"] == "release/" + plan["id"]
        and type(ref["iid"]) is int
        and ref["iid"] > 0,
        "MR binding",
    )
    check(
        meta["project"] == c["source_id"] and meta["pipeline"] == request["pipeline"],
        "source",
    )
    target = plan["target"]
    check(
        target["environment"] == "prd"
        and plan["tested"]["environment"] == "stg"
        and target["service"] == plan["tested"]["service"] == service
        and all(
            re.fullmatch("[0-9a-f]{64}", record["snapshot"])
            and record["path"]
            == f"projects/{c['project']}/{service}/{env}/{c['clusters'][env]}/snapshots/{record['snapshot']}"
            for env, record in (("prd", target), ("stg", plan["tested"]))
        ),
        "target binding",
    )
    compare(info, plan, c)
    if rollback:
        recovery.proof(c, data, plan)
    else:
        check(plan["mode"] == ("B" if "legacy" in c else "A"), "wrong release mode")
        supply.verify_controls(c, meta)
        check(
            supply.release_controls(c, meta, plan["tested"]) == plan["security"],
            "release security evidence changed",
        )
        recovery.images_match(c, plan, supply.verify(c, meta))
        check(
            intent(c, source, request["iid"]) == request, "issue withdrawn or changed"
        )
    check(
        Review(c, requests).approved(ref, plan, merged=True) == operation["pm"],
        "approval changed",
    )
    check(active(root, service) == data, "lease changed during verification")
    window(c, operation, rollback)
    return plan["id"]


def review(value, authorize):
    check(
        value["apiVersion"] == API and value["kind"] == "AdmissionReview",
        "review envelope",
    )
    info = value["request"]
    uid = info["uid"]
    check(isinstance(uid, str) and 0 < len(uid) <= 128, "UID")
    response = dict(uid=uid, allowed=False)
    event = dict(uid=uid)
    try:
        event["release"] = authorize(info)
        response["allowed"] = True
    except Exception as exc:
        # Never send API payloads, command lines or tokens in errors.
        event["failure"] = type(exc).__name__
        response["status"] = dict(
            code=403,
            message="Release gate denied. Check approval, evidence, target and lease.",
        )
    print(
        json.dumps(dict(event, allowed=response["allowed"])),
        file=sys.stderr,
        flush=True,
    )
    return dict(apiVersion=API, kind="AdmissionReview", response=response)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            length = int(self.headers["Content-Length"])
            check(
                self.path == "/validate"
                and self.headers.get_content_type() == "application/json"
                and not self.headers.get("Transfer-Encoding")
                and 0 < length <= 1048576,
                "invalid request",
            )
            start = time.monotonic()

            def authorize(info):
                rid = self.server.authorize(info)
                check(time.monotonic() - start < 18, "deadline")
                return rid

            result = review(load_json(self.rfile.read(length)), authorize)
            payload = json.dumps(result).encode()
        except Exception:
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class Server(ThreadingHTTPServer):
    def __init__(self, address, tls, authorize):
        super().__init__(address, Handler)
        self.tls = tls
        self.authorize = authorize
        self.slots = threading.BoundedSemaphore(8)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, address)

    def process_request_thread(self, request, address):
        try:
            request.settimeout(5)
            with self.tls.wrap_socket(request, server_side=True) as conn:
                self.finish_request(conn, address)
        except OSError:
            pass
        finally:
            request.close()
            self.slots.release()


def serve():
    p = argparse.ArgumentParser()
    for field in ("config", "state", "cert", "key"):
        p.add_argument("--" + field, type=Path, required=True)
    p.add_argument("--listen", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8443)
    args = p.parse_args()
    c = load_json(args.config.read_text())
    supply.validate_config(c)
    check(
        args.listen in ("127.0.0.1", "localhost"), "use the authenticated local gateway"
    )
    source = GitLab(c["gitlab"], c["source_id"], "SOURCE_READ")
    requests = GitLab(c["gitlab"], c["requests_id"], "REQUESTS_READ")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(args.cert, args.key)

    def authorize(info):
        return decide(c, args.state, info, source, requests)

    with Server((args.listen, args.port), tls, authorize) as server:
        server.serve_forever()


if __name__ == "__main__":
    serve()
