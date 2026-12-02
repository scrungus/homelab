"""Integration fixtures for a disposable Kubernetes API server without a Job controller."""

import argparse
import copy
import json
import subprocess
import time
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("--disposable-cluster", required=True, action="store_true")
parser.parse_args()


def call(*args, body=None, positive=True):
    p = subprocess.run(args, input=body, text=True, capture_output=True)
    if positive and p.returncode:
        raise RuntimeError(p.stderr)
    return p


server = call(
    "kubectl",
    "config",
    "view",
    "--minify",
    "-o",
    "jsonpath={.clusters[0].cluster.server}",
).stdout
if server != "https://127.0.0.1:29443":
    raise SystemExit("requires isolated loopback test server")
ns = "arc-jobs"
call("kubectl", "create", "namespace", ns)
image = "pytorch/pytorch@sha256:" + "a" * 64
render = call(
    "helm", "template", ns, "helm/arc-jobs", "--set-string", "workerImage=" + image
).stdout
call("kubectl", "create", "-n", ns, "-f", "-", body=render)
# Recorded from research-bot e7cce36 arc_lab.gpu.template, with a synthetic pin.
job = json.loads((Path(__file__).parent / "fixtures/arc-diagnostic.json").read_text())
dispatcher = "system:serviceaccount:arc-jobs:arc-dispatch"


def submit(obj, user=dispatcher):
    return call(
        "kubectl",
        "create",
        "-n",
        ns,
        "--dry-run=server",
        "--as=" + user,
        "-f",
        "-",
        body=json.dumps(obj),
        positive=False,
    )


for _ in range(40):
    if "Only the ARC dispatcher" in submit(job, "wrong-account").stderr:
        break
    time.sleep(0.25)
else:
    raise RuntimeError("policy did not enforce: " + submit(job, "wrong-account").stderr)
positive = submit(job)
assert positive.returncode == 0, positive.stderr
for area, key, value in [
    ("container", "image", "pytorch/pytorch@sha256:" + "b" * 64),
    ("container", "command", ["python3", "--version"]),
    ("container", "args", ["unexpected"]),
    ("pod", "automountServiceAccountToken", True),
    ("pod", "serviceAccountName", "default"),
    ("pod", "volumes", [{"name": "unexpected", "emptyDir": {}}]),
    ("pod", "hostNetwork", True),
    ("container", "securityContext", {"privileged": True}),
    ("pod", "securityContext", {"runAsUser": 0}),
    ("container", "resources", {"limits": {"cpu": "2"}}),
    ("job", "activeDeadlineSeconds", 100),
    ("job", "parallelism", 2),
]:
    bad = copy.deepcopy(job)
    spec = bad["spec"]["template"]["spec"]
    {"pod": spec, "container": spec["containers"][0], "job": bad["spec"]}[area][key] = (
        value
    )
    result = submit(bad)
    native_denial = (
        key == "securityContext" and "privileged: Forbidden" in result.stderr
    )
    assert result.returncode and (
        "arc-jobs-diagnostic" in result.stderr or native_denial
    ), (key, result.stderr)
print("Allowed canonical Job; rejected wrong identity and 12 altered Jobs")

outside = copy.deepcopy(job)
outside["metadata"]["namespace"] = "default"
result = call(
    "kubectl",
    "create",
    "--dry-run=server",
    "--as=wrong-account",
    "-f",
    "-",
    body=json.dumps(outside),
    positive=False,
)
assert result.returncode == 0, result.stderr
call("kubectl", "delete", "podtemplate/arc-approved-diagnostic", "-n", ns)
for _ in range(40):
    denial = submit(job)
    if denial.returncode and "parameter" in denial.stderr.lower():
        break
    time.sleep(0.25)
else:
    raise AssertionError("missing operator template did not deny Job")
print("Unrelated namespace unaffected; missing approval denied")
