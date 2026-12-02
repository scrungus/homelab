"""Admission and RBAC integration test with an isolated Kubernetes 1.31 API and no worker."""

import copy
import json
import subprocess
import sys
import time


def run(*args, data=None, expect=True):
    p = subprocess.run(args, input=data, capture_output=True, text=True)
    if expect and p.returncode:
        raise RuntimeError(p.stderr)
    return p


assert sys.argv[1:] == ["--disposable-cluster"]
assert (
    run(
        "kubectl",
        "config",
        "view",
        "--minify",
        "-o",
        "jsonpath={.clusters[0].cluster.server}",
    ).stdout
    == "https://127.0.0.1:29443"
)
ns = "arc-dev"
user = "system:serviceaccount:arc-dev:arc-developer"
run("kubectl", "create", "namespace", ns)
run(
    "kubectl", "label", "namespace", ns, "pod-security.kubernetes.io/enforce=restricted"
)
chart = run("helm", "template", ns, "helm/arc-dev").stdout
run("kubectl", "create", "-n", ns, "-f", "-", data=chart)
# envtest runs no quota controller; publish its normal initial status for admission.
quota = json.loads(
    run("kubectl", "get", "quota", "arc-dev-limits", "-n", ns, "-o", "json").stdout
)
hard = quota["spec"]["hard"]
run(
    "kubectl",
    "patch",
    "quota",
    "arc-dev-limits",
    "--subresource=status",
    "-n",
    ns,
    "--type=merge",
    "-p",
    json.dumps({"status": {"hard": hard, "used": {k: "0" for k in hard}}}),
)

for verb, resource, namespace, answer in [
    ("create", "jobs.batch", ns, "yes"),
    ("patch", "deployments.apps", ns, "yes"),
    ("delete", "pods", ns, "yes"),
    ("get", "pods/log", ns, "yes"),
    ("get", "secrets", ns, "no"),
    ("list", "secrets", ns, "no"),
    ("create", "roles.rbac.authorization.k8s.io", ns, "no"),
    ("patch", "rolebindings.rbac.authorization.k8s.io", ns, "no"),
    ("create", "serviceaccounts/token", ns, "no"),
    ("create", "pods/exec", ns, "no"),
    ("update", "pods/ephemeralcontainers", ns, "no"),
    ("create", "jobs.batch", "default", "no"),
    ("get", "pods", "arc-jobs", "no"),
    ("get", "pods", "default", "no"),
]:
    base, _, subresource = resource.partition("/")
    flags = ["--subresource=" + subresource] if subresource else []
    p = run(
        "kubectl",
        "auth",
        "can-i",
        verb,
        base,
        *flags,
        "-n",
        namespace,
        "--as=" + user,
        expect=False,
    )
    assert p.stdout.strip() == answer, (verb, resource, p.stderr)
print("developer RBAC checks passed")
res = {"cpu": "10m", "memory": "32Mi", "ephemeral-storage": "16Mi"}
c = {
    "name": "experiment",
    "image": "example.invalid/toy",
    "resources": {"limits": res, "requests": res},
    "securityContext": {
        "allowPrivilegeEscalation": False,
        "capabilities": {"drop": ["ALL"]},
    },
}
spec = {
    "restartPolicy": "Never",
    "automountServiceAccountToken": False,
    "serviceAccountName": "arc-workload",
    "securityContext": {
        "runAsNonRoot": True,
        "runAsUser": 65532,
        "seccompProfile": {"type": "RuntimeDefault"},
    },
    "containers": [c],
}


def submit(kind, body):
    meta = {"name": "arc-toy", "labels": {"app": "toy"}}
    body = copy.deepcopy(body)
    workload = {"apiVersion": "v1", "kind": kind, "metadata": meta, "spec": body}
    if kind != "Pod":
        workload["apiVersion"] = "batch/v1" if kind == "Job" else "apps/v1"
        workload["spec"] = {
            "template": {"metadata": {"labels": meta["labels"]}, "spec": body}
        }
        if kind == "Deployment":
            body["restartPolicy"] = "Always"
            workload["spec"]["selector"] = {"matchLabels": meta["labels"]}
    return run(
        "kubectl",
        "create",
        "--dry-run=server",
        "-n",
        ns,
        "--as=" + user,
        "-f",
        "-",
        data=json.dumps(workload),
        expect=False,
    )


for _ in range(30):
    if (
        "tokenless workspace"
        in submit("Job", {**spec, "serviceAccountName": "arc-developer"}).stderr
    ):
        break
    time.sleep(0.3)
for kind in ["Pod", "Job", "Deployment"]:
    p = submit(kind, spec)
    assert p.returncode == 0, (kind, p.stderr)
    for field, value in [
        ("serviceAccountName", "arc-developer"),
        ("automountServiceAccountToken", True),
        ("imagePullSecrets", [{"name": "example"}]),
        ("volumes", [{"name": "example", "secret": {"secretName": "example"}}]),
        (
            "volumes",
            [
                {
                    "name": "example",
                    "projected": {
                        "sources": [{"serviceAccountToken": {"path": "token"}}]
                    },
                }
            ],
        ),
        ("volumes", [{"name": "example", "hostPath": {"path": "/"}}]),
        ("hostNetwork", True),
    ]:
        p = submit(kind, {**spec, field: value})
        # Pod Security enforces hostNetwork on actual Pods; demand an ARC
        # template-level rejection too so invalid Jobs cannot enter the queue.
        assert p.returncode and ("arc-dev-" in p.stderr or "PodSecurity" in p.stderr), (
            kind,
            field,
            p.stderr,
        )
    for field, value in [
        ("envFrom", [{"secretRef": {"name": "example"}}]),
        (
            "env",
            [
                {
                    "name": "X",
                    "valueFrom": {"secretKeyRef": {"name": "example", "key": "x"}},
                }
            ],
        ),
    ]:
        p = submit(kind, {**spec, "containers": [{**c, field: value}]})
        assert p.returncode and "arc-dev-" in p.stderr, (kind, field, p.stderr)
print(
    "three positive workload shapes and forbidden identity, credentials and host access verified"
)
