"""Compare the actual AdmissionReview object to one resource in the approved snapshot."""

import copy
import hashlib
import ipaddress
import json
import re

import yaml
from http_api import check

KINDS = {
    "Deployment": ("apps", "deployments"),
    "Service": ("", "services"),
    "ConfigMap": ("", "configmaps"),
}


def default(obj, key, value):
    # Only strip explicitly modelled API server defaults.
    if key in obj and type(obj[key]) is type(value) and obj[key] == value:
        del obj[key]


def deployment(spec):
    default(spec["strategy"], "type", "RollingUpdate")
    template = spec["template"]
    default(template["metadata"], "creationTimestamp", None)
    pod = template["spec"]
    for k, v in dict(
        restartPolicy="Always",
        dnsPolicy="ClusterFirst",
        schedulerName="default-scheduler",
    ).items():
        default(pod, k, v)
    for vol in pod["volumes"]:
        if "configMap" in vol:
            default(vol["configMap"], "defaultMode", 420)
    (app,) = pod["containers"]
    default(app, "terminationMessagePath", "/dev/termination-log")
    default(app, "terminationMessagePolicy", "File")
    for port in app["ports"]:
        default(port, "protocol", "TCP")
    for name in ("readinessProbe", "startupProbe", "livenessProbe"):
        probe = app[name]
        default(probe["httpGet"], "scheme", "HTTP")
        default(probe, "successThreshold", 1)
        default(probe, "failureThreshold", 3)
        default(probe, "timeoutSeconds", 1)
    return app["image"]


def service(spec, old):
    for port in spec["ports"]:
        default(port, "protocol", "TCP")
    default(spec, "sessionAffinity", "None")
    default(spec, "internalTrafficPolicy", "Cluster")
    default(spec, "ipFamilyPolicy", "SingleStack")
    if "clusterIP" in spec:
        ip = spec.pop("clusterIP")
        family = "IPv" + str(ipaddress.ip_address(ip).version)
        if old:
            check(ip == old["spec"]["clusterIP"], "cluster IP changed")
        default(spec, "clusterIPs", [ip])
        default(spec, "ipFamilies", [family])


def clean(obj, info, app, namespace):
    meta = obj["metadata"]
    for key in (
        "uid",
        "resourceVersion",
        "generation",
        "creationTimestamp",
        "managedFields",
        "selfLink",
    ):
        meta.pop(key, None)
    obj.pop("status", None)
    labels = meta.get("labels", {})
    default(labels, "app.kubernetes.io/instance", app)
    default(meta, "labels", {})
    annotations = meta.get("annotations", {})
    g = info["kind"]["group"]
    default(
        annotations,
        "argocd.argoproj.io/tracking-id",
        f"{app}:{g}/{obj['kind']}:{namespace}/{meta['name']}",
    )
    # Client-side apply stores the previous input here. Never use it for admission.
    annotations.pop("kubectl.kubernetes.io/last-applied-configuration", None)
    if obj["kind"] == "Deployment":
        key = "deployment.kubernetes.io/revision"
        if key in annotations:
            check(re.fullmatch("[0-9]+", annotations.pop(key)), "revision")
    default(meta, "annotations", {})
    if obj["kind"] == "Deployment":
        return deployment(obj["spec"])
    if obj["kind"] == "Service":
        service(obj["spec"], info.get("oldObject"))


def compare(info, plan, c):
    namespace = c["namespaces"]["prd"]
    target = plan["target"]
    check(
        info["namespace"] == namespace
        and info["operation"] in ("CREATE", "UPDATE")
        and not info.get("subResource"),
        "operation",
    )
    obj = copy.deepcopy(info["object"])
    kind = obj["kind"]
    group, resource = KINDS[kind]
    version = group + "/v1" if group else "v1"
    check(
        info["kind"] == dict(group=group, version="v1", kind=kind)
        and info["resource"] == dict(group=group, version="v1", resource=resource)
        and obj["apiVersion"] == version
        and obj["metadata"]["name"] == info["name"],
        "resource",
    )
    if info["operation"] == "UPDATE":
        old = info["oldObject"]
        check(
            old["metadata"]["name"] == info["name"]
            and old["metadata"]["namespace"] == namespace
            and old["kind"] == kind,
            "old object",
        )
    data = "\n".join(plan["rendered"]) + "\n"
    check(hashlib.sha256(data.encode()).hexdigest() == target["snapshot"], "snapshot")
    resources = list(yaml.safe_load_all(data))
    docs = {r["kind"]: r for r in resources}
    check(
        len(resources) == 3
        and docs.keys() == KINDS.keys()
        and all(d["metadata"]["namespace"] == namespace for d in resources),
        "resource set",
    )
    app = c["project"] + "-prd-" + c["service"]
    expected = docs[kind]
    actual_image = clean(obj, info, app, namespace)
    clean(expected, info, app, namespace)
    if kind == "Deployment":
        check(actual_image == target["image"], "workload image")
    # Comparing serialized JSON avoids treating false == 0 or true == 1.
    check(
        json.dumps(obj, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "object differs from approval",
    )
