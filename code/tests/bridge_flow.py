"""Offline contract tests. Real Git clones, snapshots and pushes, fake external responses."""

import base64
import copy
import datetime
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(sys.argv.pop(1)).resolve()
BRIDGE = ROOT / "release-management" / "bridge"
sys.path[:0] = [str(BRIDGE), str(TOOLS / "tools")]
import admission
import approval
import controller
import recovery
import objects
import supply
import security
from delivery import Delivery
from journal import Journal
from target import git


def stamp(offset):
    return datetime.datetime.fromtimestamp(time.time() + offset, datetime.UTC).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


class Fake:
    def __init__(self):
        self.sha = "a" * 40
        self.author = 301
        self.form = json.loads((BRIDGE / "request.example.json").read_text())
        self.form.update(start=stamp(-60), last_start=stamp(1200))
        self.state = "opened"
        self.merged = False
        self.voter = None
        self.mrsha = "c" * 40
        self.issue = 7
        self.failed = None
        self.base = "b" * 40
        self.since = "v1"
        self.tasks = [
            dict(
                name=name,
                id=i + 1,
                status="success",
                allow_failure=False,
                pipeline={"id": 912, "project_id": 101},
                stage=supply.STAGES[name],
                tag=False,
                ref="main",
                commit={"id": self.sha},
                runner={"id": 202 if name == "quality" else 201},
            )
            for i, name in enumerate(sorted(supply.REQUIRED))
        ]

    def __call__(self, path, method="GET", body=None, **kwargs):
        if path == "":
            return dict(
                id=101,
                default_branch="main",
                ci_config_path="go-api.yml@delivery-lab/platform/ci-templates:lab-v0.12",
            )
        if path == "/pipelines/" + str(self.form["pipeline"]):
            return dict(
                project_id=101,
                id=self.form["pipeline"],
                ref="main",
                sha=self.sha,
                status="success",
                source="push",
            )
        if path.endswith("/jobs?per_page=100&include_retried=false"):
            return self.tasks
        if path == "/repository/branches/main":
            return dict(protected=True, commit={"id": self.sha})
        if path.startswith("/members/all/"):
            return dict(id=int(path.split("/")[-1]), state="active", access_level=30)
        if path.startswith("/issues"):
            issue = dict(
                project_id=101,
                iid=self.issue,
                description=json.dumps(self.form),
                author={"id": self.author},
                state=self.state,
                labels=["release"],
                updated_at=self.since,
            )
            return ([issue] if self.state == "opened" else []) if "?" in path else issue
        raise AssertionError(path)

    def requests(self, path, method="GET", body=None):
        if path == "/repository/branches/main":
            return dict(
                protected=True, commit={"id": "d" * 40 if self.merged else self.base}
            )
        if path == "/repository/commits/" + "d" * 40:
            return dict(id="d" * 40, parent_ids=[self.base, self.mrsha])
        if path == "/repository/commits":
            (self.action,) = body["actions"]
            self.branch = body["branch"]
            return dict(parent_ids=[self.base], id=self.mrsha)
        if path == "/merge_requests":
            return {"iid": 88}
        if path == "/merge_requests/88":
            return dict(
                iid=88,
                merge_commit_sha="d" * 40 if self.merged else None,
                state="merged" if self.merged else "opened",
                author={"id": 103},
                sha=self.mrsha,
                source_project_id=102,
                target_project_id=102,
                source_branch=self.branch,
                head_pipeline={
                    "project_id": 102,
                    "source": "merge_request_event",
                    "sha": self.mrsha,
                    "status": "success",
                },
                target_branch="main",
                merge_user={"id": 103},
            )
        if path.endswith("/versions"):
            return [dict(head_commit_sha=self.mrsha, base_commit_sha=self.base)]
        if path.endswith("/diffs"):
            return [dict(new_file=True, new_path=self.action["file_path"])]
        if path.endswith("/approval_state"):
            return dict(
                approval_rules_overwritten=False,
                rules=[
                    dict(
                        name="project-a-production",
                        approvals_required=1,
                        approved=bool(self.voter),
                        approved_by=[{"id": self.voter}],
                    )
                ],
            )
        if path.endswith("/merge"):
            if method != "PUT" or body["sha"] != self.mrsha or self.merged:
                raise AssertionError("incorrect merge")
            self.merged = True
            return dict(state="merged", sha=self.mrsha)
        if path.startswith("/repository/files/"):
            return dict(
                content=base64.b64encode(self.action["content"].encode()).decode()
            )
        return self(path, method, body)


class Fixture:
    integrated = False

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        src = self.root / "source"
        for folder in ("components", "projects"):
            shutil.copytree(
                TOOLS / folder,
                src / folder,
                ignore=shutil.ignore_patterns("snapshots", "target.yaml"),
            )
        git(src, "init", "-q", "-b", "main")
        git(src, "config", "user.name", "test")
        git(src, "config", "user.email", "pilot@example.invalid")
        git(src, "add", ".")
        git(src, "commit", "-qm", "inputs")
        self.remote = self.root / "remote.git"
        git(src, "clone", "--bare", "-q", str(src), str(self.remote))
        self.c = json.loads((BRIDGE / "config.example.json").read_text())
        self.c.update(enabled=True, policy_revision="offline-test")
        self.ready = True
        self.on_sync = None
        self.c["gitops"] = str(self.remote)
        self.fake = Fake()
        if self.integrated:
            self.c["security"] = json.loads(
                (BRIDGE / "security.example.json").read_text()
            )
            self.enterContext(patch.dict(os.environ, SECURITY_READ="fixture"))
            self.enterContext(patch.object(security, "call", self.get_report))
        self.pm = approval.Review(self.c, self.fake.requests)
        self.j = Journal(self.root, self.c)
        self.addCleanup(self.j.close)
        self.syncs = 0
        self.meta = dict(
            supply.source(self.c, self.fake, 912),
            checked=int(time.time()),
            db_updated=int(time.time()),
            policy=approval.fingerprint(self.c),
            security={},
            analysis="ce12",
            digest="sha256:" + "a" * 64,
            archive="f" * 64,
        )
        self.issue = "go-api-issue-7"
        self.sig = True
        self.fail_sync = False
        self.enterContext(patch.object(supply, "sonar", lambda *a: None))
        self.enterContext(patch.object(supply, "verify", self.verify))
        if self.integrated:
            self.reports = {"candidate": self.make_report(None)}
            self.meta["security"] = security.assess(self.c, self.meta)
        self.tick(stage=True)
        if self.integrated:
            tested = self.j.get("go-api-ci-912")[1]["record"]
            self.reports["release"] = self.make_report(tested)

    def verify(self, c, meta):
        if not self.sig:
            raise ValueError("revoked")
        return supply.repository(c) + "@" + meta["digest"]

    def tick(self, stage=False, reconcile=False):
        with tempfile.TemporaryDirectory() as work:
            d = Delivery(self.c, work)
            d.read = lambda *a: None
            d.pods = lambda *a: {"items": []}

            def check_gate():
                if not self.ready:
                    raise ValueError("gate missing")

            d.admission_ready = check_gate

            def sync(record, guard):
                guard()
                self.syncs += 1
                if self.on_sync:
                    self.on_sync(self.j.get(self.issue)[1])
                if self.fail_sync:
                    raise TimeoutError("lost reply")

            d.sync = sync
            d.observe = lambda rec, sha: self.assertEqual(sha, self.fake.sha)
            worker = controller.Controller(self.c, self.j, d, self.fake, self.pm)
            if reconcile:
                worker.reconcile(7)
            elif stage:
                worker.stage(self.meta)
            else:
                worker.tick()

    def files(self):
        return git(self.remote, "ls-tree", "-r", "--name-only", "HEAD").splitlines()


class ExternalChecks(Fixture, unittest.TestCase):
    integrated = True

    def make_report(self, tested):
        task = self.c["security"]["tasks"][int(tested is not None)]
        return dict(
            schema="security/v1",
            task=task["name"],
            provider=task["provider"],
            phase=task["phase"],
            verdict="pass",
            subject=security.subject(self.c, self.meta, tested),
            report_id="approved-23",
            report_sha256="1" * 64,
            finished_at=int(time.time()),
            expires_at=int(time.time()) + 3600,
        )

    def get_report(self, url, headers, **kwargs):
        return self.reports[url.split("/")[-3]]

    def test_release_evidence_checked_before_merge(self):
        self.tick()
        self.fake.voter = 401
        self.reports["release"]["report_sha256"] = "2" * 64
        self.assertRaisesRegex(ValueError, "security evidence changed", self.tick)
        self.assertFalse(self.fake.merged)
        self.assertEqual(self.syncs, 0)

    def test_missing_candidate_report(self):
        self.reports["candidate"]["verdict"] = "pending"
        self.assertRaises(ValueError, self.tick)
        self.assertEqual(self.j.get(self.issue)[0], "new")
        self.assertFalse(
            any("/prd/" in f and f.endswith("target.yaml") for f in self.files())
        )

    def test_evidence_rechecked_at_admission(self):
        self.tick()
        self.fake.voter = 402

        def admission_checks(data):
            plan = data["plan"]
            obj = next(
                o
                for o in yaml.safe_load_all("\n".join(plan["rendered"]))
                if o["kind"] == "Deployment"
            )
            info = dict(
                userInfo={"username": self.c["argo_prd_user"]},
                operation="CREATE",
                kind=dict(group="apps", version="v1", kind="Deployment"),
                resource=dict(group="apps", version="v1", resource="deployments"),
                object=obj,
                namespace=obj["metadata"]["namespace"],
                name=obj["metadata"]["name"],
            )

            def decide():
                return admission.decide(
                    self.c, self.root, info, self.fake, self.fake.requests
                )

            self.assertEqual(decide(), plan["id"])
            for phase in self.reports:
                with patch.dict(self.reports[phase], verdict="revoked"):
                    self.assertRaises(ValueError, decide)
            self.assertEqual(decide(), plan["id"])

        self.on_sync = admission_checks
        self.tick()
        self.assertEqual(self.j.get(self.issue)[0], "completed")


class Flow(Fixture, unittest.TestCase):
    def test_single_approval(self):
        self.tick()
        self.tick()
        self.assertIn(
            "projects/project-a/go-api/stg/cluster-a-stg/target.yaml", self.files()
        )
        self.assertFalse(
            any(
                "/prd/" in path and path.endswith("target.yaml")
                for path in self.files()
            )
        )
        self.fake.voter = 401
        self.tick()
        self.tick()
        self.assertEqual(self.syncs, 1)
        self.assertEqual(self.j.get(self.issue)[0], "completed")
        self.assertEqual(
            [x for x in self.files() if "/prd/" in x and x.endswith("target.yaml")],
            ["projects/project-a/go-api/prd/cluster-a-prd/target.yaml"],
        )

    def test_unknown_result_blocks_retry(self):
        self.tick()
        self.fake.voter = 402
        self.fail_sync = True
        self.assertRaises(TimeoutError, self.tick)
        self.assertRaises(ValueError, self.tick)
        self.assertEqual(self.syncs, 1)
        self.assertEqual(self.j.get(self.issue)[0], "syncing")

    def test_read_only_reconciliation(self):
        self.tick()
        self.fake.voter = 401
        self.fail_sync = True
        self.assertRaises(TimeoutError, self.tick)
        before = git(self.remote, "rev-parse", "HEAD")
        self.tick(reconcile=True)
        self.assertEqual(self.j.get(self.issue)[0], "completed")
        self.assertEqual(self.syncs, 1)
        self.assertEqual(before, git(self.remote, "rev-parse", "HEAD"))

    def test_frozen(self):
        self.tick()
        self.fake.voter = 401
        (self.root / "STOP").touch()
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_stale_mr(self):
        self.tick()
        self.fake.voter = 401
        self.fake.mrsha = "f" * 40
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_withdraw(self):
        self.tick()
        self.fake.voter = 401
        self.fake.state = "closed"
        self.tick()
        self.assertEqual(self.j.get(self.issue)[0], "cancelled")
        self.assertFalse(self.fake.merged)

    def test_wrong_approver(self):
        self.tick()
        self.fake.voter = 301
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_scan_skipped(self):
        self.tick()
        self.fake.voter = 401
        self.fake.tasks[0]["status"] = "skipped"
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_changed_issue(self):
        self.tick()
        self.fake.voter = 402
        self.fake.form["purpose"] = "changed"
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_sql_rejected(self):
        self.fake.form["sql"] = "no"
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_signature_revoked(self):
        self.tick()
        self.fake.voter = 401
        self.sig = False
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)

    def test_missing_registration(self):
        self.tick()
        self.fake.voter = 401
        self.ready = False
        self.assertRaises(ValueError, self.tick)
        self.assertFalse(self.fake.merged)
        self.assertEqual(self.syncs, 0)

    def test_admission(self):
        self.tick()
        self.fake.voter = 401

        def exercise(data):
            plan = data["plan"]
            docs = {
                o["kind"]: o for o in yaml.safe_load_all("\n".join(plan["rendered"]))
            }

            def call(kind="Deployment", op="CREATE", modify=None):
                obj = copy.deepcopy(docs[kind])
                group, resource = objects.KINDS[kind]
                info = dict(
                    uid="uid-1",
                    userInfo={"username": self.c["argo_prd_user"]},
                    object=obj,
                    namespace="project-a-prd",
                    name=obj["metadata"]["name"],
                    operation=op,
                    kind=dict(group=group, version="v1", kind=kind),
                    resource=dict(group=group, version="v1", resource=resource),
                )
                if op == "UPDATE":
                    info["oldObject"] = copy.deepcopy(obj)
                if modify:
                    modify(info)
                return admission.review(
                    dict(
                        apiVersion=admission.API, kind="AdmissionReview", request=info
                    ),
                    lambda i: admission.decide(
                        self.c, self.root, i, self.fake, self.fake.requests
                    ),
                )["response"]["allowed"]

            self.request_gate = call
            for kind in docs:
                self.assertTrue(call(kind))
                self.assertTrue(call(kind, "UPDATE"))
                self.assertFalse(call(kind, "DELETE"))

            def defaults(i):
                obj = i["object"]
                obj["metadata"].update(
                    uid="1",
                    generation=1,
                    labels={
                        **obj["metadata"]["labels"],
                        "app.kubernetes.io/instance": "project-a-prd-go-api",
                    },
                )
                pod = obj["spec"]["template"]["spec"]
                pod.update(
                    restartPolicy="Always",
                    dnsPolicy="ClusterFirst",
                    schedulerName="default-scheduler",
                )
                pod["containers"][0]["livenessProbe"].update(
                    successThreshold=1, failureThreshold=3
                )

            self.assertTrue(call(modify=defaults))
            self.assertTrue(
                call(
                    "Service",
                    modify=lambda i: i["object"]["spec"].update(
                        clusterIP="10.0.0.2",
                        clusterIPs=["10.0.0.2"],
                        ipFamilies=["IPv4"],
                    ),
                )
            )

            def pod(i):
                return i["object"]["spec"]["template"]["spec"]

            changes = [
                lambda i: i.update(namespace="project-b-prd"),
                lambda i: i.update(userInfo={"username": "supplier"}),
                lambda i: i.update(subResource="scale"),
                lambda i: pod(i)["containers"][0].update(
                    image="registry.example.invalid/project-a/go-api:latest"
                ),
                lambda i: pod(i)["containers"][0].update(
                    image=plan["target"]["image"][:-1] + "f"
                ),
                lambda i: pod(i).update(initContainers=[{"name": "unexpected"}]),
                lambda i: pod(i)["containers"][0].update(command=["unexpected"]),
                lambda i: pod(i).update(serviceAccountName="different"),
                lambda i: pod(i)["containers"][0]["securityContext"].update(
                    privileged=True
                ),
                lambda i: i["object"]["metadata"].update(
                    annotations={"unapproved": "true"}
                ),
                lambda i: i["object"]["spec"].update(replicas=9),
            ]
            for change in changes:
                self.assertFalse(call(modify=change))
            self.assertFalse(
                call(
                    "ConfigMap",
                    modify=lambda i: i["object"]["data"].update(environment="stg"),
                )
            )
            self.assertFalse(
                call(
                    "Service",
                    modify=lambda i: i["object"]["spec"].update(type="NodePort"),
                )
            )
            self.sig = False
            self.assertFalse(call())
            self.sig = True
            self.fake.voter = 301
            self.assertFalse(call())
            self.fake.voter = 401
            self.fake.state = "closed"
            self.assertFalse(call())
            self.fake.state = "opened"
            stop = self.root / "STOP-go-api"
            stop.touch()
            self.assertFalse(call())
            stop.unlink()
            with patch("time.time", return_value=data["admit_from"] + 120):
                self.assertFalse(call())
            self.fake.action["content"] += " "
            self.assertFalse(call())
            self.fake.action["content"] = self.fake.action["content"][:-1]
            with patch.object(supply, "verify", side_effect=TimeoutError):
                self.assertFalse(call())
            self.assertTrue(call())

        self.on_sync = exercise
        self.tick()
        self.assertFalse(self.request_gate())

    def test_lost_worker_closes_admission(self):
        self.tick()
        self.fake.voter = 401
        self.fail_sync = True
        self.on_sync = lambda data: self.assertEqual(
            admission.active(self.root, "go-api"), data
        )
        self.assertRaises(TimeoutError, self.tick)
        with self.assertRaisesRegex(ValueError, "no active sync"):
            admission.active(self.root, "go-api")

    def test_concurrent_writer(self):
        with tempfile.TemporaryDirectory() as w1, tempfile.TemporaryDirectory() as w2:
            a, b = Delivery(self.c, w1), Delivery(self.c, w2)
            ra = a.prepare("prd", "sha256:" + "a" * 64)
            rb = b.prepare("prd", "sha256:" + "b" * 64)
            a.push(ra, None, lambda: None, False)
            self.assertRaises(ValueError, b.push, rb, None, lambda: None, False)


class DeploymentCycles(Fixture, unittest.TestCase):
    """Two releases, then rollback, with real GitOps and SQLite operations."""

    legacy = False

    def setUp(self):
        self.saved_files = {}
        self.live = None
        self.observed = []
        self.reports = {}
        self.sync_failed = False
        super().setUp()
        self.pm = approval.Review(self.c, self.gitlab)

    def gitlab(self, path, method="GET", body=None):
        if path.startswith("/repository/files/") and path.endswith("?ref=main"):
            content = self.saved_files[path.split("%2F")[1].split("?")[0]]
            return {"content": base64.b64encode(content.encode()).decode()}
        result = self.fake.requests(path, method, body)
        if path.endswith("/merge"):
            self.saved_files[self.fake.action["file_path"].split("/")[1]] = (
                self.fake.action["content"]
            )
        return result

    def worker(self):
        d = Delivery(self.c, self.enterContext(tempfile.TemporaryDirectory()))
        d.admission_ready = lambda: None
        d.confirm = lambda record, sha=None: self.assertEqual(record, self.live)
        d.pods = lambda env: {"items": []}

        def read(env, management, kind, name):
            if self.live:
                return next(
                    doc
                    for doc in yaml.safe_load_all(d.manifest(self.live))
                    if doc["kind"].lower() == kind
                )

        d.read = read

        def application(env):
            if not self.live:
                return None
            from bootstrap import applications

            app = applications(d.routes[env], self.c["gitops"])["spec"]["template"]
            app["metadata"]["namespace"] = "argocd"
            app["spec"]["source"].update(
                path=self.live["path"], targetRevision=self.live["revision"]
            )
            app["status"] = dict(
                sync={"revision": self.live["revision"]},
                operationState={"phase": "Succeeded"},
            )
            return app

        d.app = application

        def sync(record, guard):
            guard()
            self.syncs += 1
            phase, data = self.j.get(self.issue)
            op = data.get("rollback", data)
            plan = op["plan"]
            self.assertEqual(record, plan["target"])
            self.assertEqual(d.pointer("prd"), controller.pin(record))
            obj = next(
                doc
                for doc in yaml.safe_load_all(d.manifest(record))
                if doc["kind"] == "Deployment"
            )
            info = dict(
                userInfo={"username": self.c["argo_prd_user"]},
                object=obj,
                namespace="project-a-prd",
                name=obj["metadata"]["name"],
                operation="CREATE",
                kind=dict(group="apps", version="v1", kind="Deployment"),
                resource=dict(group="apps", version="v1", resource="deployments"),
            )

            def decide():
                return admission.decide(self.c, self.root, info, self.fake, self.gitlab)

            self.assertEqual(decide(), plan["id"])
            if self.legacy:
                report = self.reports[plan["target"]["image"]]
                with patch.dict(report, verdict="revoked"):
                    self.assertRaises(ValueError, decide)
                with patch.dict(
                    obj["spec"]["template"]["spec"]["containers"][0],
                    image=plan["tested"]["image"],
                ):
                    self.assertRaises(ValueError, decide)
            if phase == "rollback_syncing":
                with patch.dict(
                    obj["spec"]["template"]["spec"]["containers"][0],
                    image=data["plan"]["target"]["image"],
                ):
                    self.assertRaises(ValueError, decide)
                with patch.object(self.fake, "voter", 301):
                    self.assertRaises(ValueError, decide)
                self.assertEqual(decide(), plan["id"])
            self.live = record
            if self.sync_failed:
                raise TimeoutError("sync response lost")

        d.sync = sync
        d.observe = lambda rec, sha: self.observed.append((rec["image"], sha))
        return controller.Controller(self.c, self.j, d, self.fake, self.pm)

    def tick(self, stage=False, **kwargs):
        if stage:
            if self.legacy:
                self.configure_legacy()
                self.attach_pair("b")
            self.worker().stage(self.meta)
            if self.legacy:
                self.report()
        else:
            self.worker().tick()

    def configure_legacy(self):
        self.c["legacy"] = json.loads((BRIDGE / "legacy.example.json").read_text())
        self.c["security"].update(
            mode="integrated",
            gateway="https://security.test",
            tasks=[
                dict(
                    name="isolated-production-test",
                    provider="ops",
                    phase="release",
                    max_age_seconds=86400,
                )
            ],
        )
        self.enterContext(patch.dict(os.environ, SECURITY_READ="test"))

        def gateway(url, headers, **kwargs):
            return self.reports[
                supply.repository(self.c) + "@sha256:" + url.split("/")[-1]
            ]

        self.enterContext(patch.object(security, "call", gateway))

    def attach_pair(self, letter):
        meta = self.meta
        meta["policy"] = approval.fingerprint(self.c)
        prd = {
            k: meta[k]
            for k in ("project", "pipeline", "sha", "policy", "checked", "db_updated")
        }
        prd.update(
            digest="sha256:" + letter * 64,
            stg_digest=meta["digest"],
            archive="4" * 64,
            comparison=dict(
                schema="config-layer/v1",
                files=self.c["legacy"]["files"],
                base_rootfs_sha256="3" * 64,
                runtime_sha256="5" * 64,
                layer_sha256="6" * 64,
            ),
            evidence={
                "production.scan.json": "7" * 64,
                "production.sbom.cdx.json": "8" * 64,
            },
        )
        meta["production"] = prd
        meta["pair_sha256"] = supply.pair_fingerprint(meta)

    def report(self):
        prd = self.meta["production"]
        tested = self.j.get("go-api-ci-" + str(self.meta["pipeline"]))[1]["record"]
        self.reports[supply.repository(self.c) + "@" + prd["digest"]] = dict(
            schema="security/v1",
            task="isolated-production-test",
            provider="ops",
            phase="release",
            verdict="pass",
            subject=security.subject(self.c, prd, tested),
            report_id="isolation-pass",
            report_sha256="1" * 64,
            finished_at=int(time.time()),
            expires_at=int(time.time()) + 7200,
        )

    def deploy(self):
        self.tick()
        self.fake.voter = 401
        self.tick()

    def second(self, lost=False):
        self.deploy()
        self.previous = self.live
        self.fake = Fake()
        self.fake.issue = 8
        self.fake.form["pipeline"] = 913
        self.fake.sha = "e" * 40
        self.issue = "go-api-issue-8"
        for task in self.fake.tasks:
            task["pipeline"]["id"] = 913
            task["commit"]["id"] = self.fake.sha
        self.meta.update(pipeline=913, sha=self.fake.sha, digest="sha256:" + "e" * 64)
        if self.legacy:
            self.attach_pair("c")
        self.worker().stage(self.meta)
        if self.legacy:
            self.report()
        if lost:
            self.sync_failed = True
            self.assertRaises(TimeoutError, self.deploy)
            self.sync_failed = False
        else:
            self.deploy()
        self.failed = self.live
        self.fake = Fake()
        self.fake.state = (
            "closed"  # a supplier cannot block recovery by closing the original issue
        )

    def recovery(self, pipeline=93):
        return recovery.Recovery(
            self.worker(), self.fake_issue(), "INC-42", pipeline, 402
        )

    def fake_issue(self):
        return int(self.issue.rsplit("-", 1)[1])

    def request(self):
        source = self.recovery(92).locate()
        now = int(time.time())
        self.recovery(92).request(dict(source=source, db_updated=now, checked=now))
        self.assertEqual(self.j.get(self.issue)[0], "rollback_approval")
        return self.j.get(self.issue)[1]["rollback"]["plan"]

    def cycle(self, lost=False):
        self.second(lost)
        head = git(self.remote, "rev-parse", "HEAD")
        plan = self.request()
        self.assertEqual(plan["target"], self.previous)
        self.assertEqual(plan["failed_target"], self.failed)
        self.assertRaises(ValueError, self.recovery().execute, 88)
        self.fake.voter = 402  # original operator cannot self-approve
        self.assertRaises(ValueError, self.recovery().execute, 88)
        self.fake.voter = 401
        self.assertRaises(ValueError, self.recovery().execute, 89)
        self.assertRaises(ValueError, self.recovery(91).execute, 88)
        self.assertEqual(head, git(self.remote, "rev-parse", "HEAD"))
        self.recovery().execute(88)
        self.assertEqual(self.j.get(self.issue)[0], "rolled_back")
        self.assertEqual(self.observed[-1], (self.previous["image"], "a" * 40))
        self.assertEqual(self.live, self.previous)
        self.assertEqual(
            git(self.remote, "diff", "--name-only", head, "HEAD"),
            "projects/project-a/go-api/prd/cluster-a-prd/target.yaml",
        )
        self.assertRaises(ValueError, self.recovery().execute, 88)
        self.assertEqual(self.syncs, 3)
        self.tick()

    def test_controlled_rollback(self):
        self.cycle()

    def test_no_first_deploy_recovery(self):
        self.deploy()
        self.assertRaisesRegex(ValueError, "no approved prior", self.recovery().locate)

    def test_rollback_timeout_reconcile(self):
        self.second()
        self.request()
        self.fake.voter = 401
        self.sync_failed = True
        self.assertRaises(TimeoutError, self.recovery().execute, 88)
        self.assertRaises(ValueError, self.tick)
        self.assertRaises(ValueError, self.recovery().execute, 88)
        self.worker().reconcile(8)
        self.assertEqual(self.j.get(self.issue)[0], "rolled_back")
        self.assertEqual(self.observed[-1], (self.previous["image"], "a" * 40))
        self.assertEqual(self.syncs, 3)

    def test_rollback_stop_and_expiry(self):
        self.second()
        head = git(self.remote, "rev-parse", "HEAD")
        (self.root / "STOP").touch()
        plan = self.request()
        self.fake.voter = 401
        self.assertRaisesRegex(ValueError, "frozen", self.recovery().execute, 88)
        (self.root / "STOP").unlink()
        self.sig = False
        self.assertRaisesRegex(ValueError, "revoked", self.recovery().execute, 88)
        self.sig = True
        with patch(
            "time.time", return_value=approval.utc(plan["request"]["last_start"]) + 1
        ):
            self.recovery().execute(88)
        self.assertEqual(self.j.get(self.issue)[0], "completed")
        self.assertEqual(head, git(self.remote, "rev-parse", "HEAD"))


class PairedCycle(DeploymentCycles):
    legacy = True

    def test_controlled_rollback(self):
        self.cycle(lost=True)
        self.assertTrue(self.live["image"].endswith("b" * 64))

    def test_mismatched_production_test(self):
        report = next(iter(self.reports.values()))
        report["subject"]["digest"] = self.meta["digest"]
        self.assertRaisesRegex(ValueError, "security evidence mismatch", self.tick)
        self.assertEqual(self.j.get(self.issue)[0], "new")
        self.assertEqual(self.syncs, 0)


if __name__ == "__main__":
    unittest.main()
