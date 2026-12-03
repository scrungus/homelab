"""Render one disposable ARC controller smoke from reviewed runner 2fe05b3a."""
import base64
import hashlib
import ipaddress
import json
from pathlib import Path
import sys

PIN = "0ed5de6b55e2e62d0c8f3d8e6c3090a35c125f32aeeb23d7ef84a3d17e3034b8"
IMAGE = "docker.io/library/python@sha256:1475c4f5b6bcb7d35e57661d6f5d7429ec4041275633c15f2b49350ac898276d"
name = "arc-k3s-dispatch-smoke"
meta = {"name": name, "namespace": "arc-controller"}
label = {"app.kubernetes.io/name": name}
archive = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(archive).hexdigest() != PIN:
    raise ValueError("unexpected controller source archive")
svc, endpoint = [str(ipaddress.IPv4Address(x)) for x in sys.argv[2:4]]
cfg = dict(apiVersion="v1", kind="ConfigMap", metadata=meta, immutable=True,
           binaryData={"source.zip": base64.b64encode(archive).decode()})
policy = dict(apiVersion="networking.k8s.io/v1", kind="NetworkPolicy", metadata=meta,
              spec=dict(podSelector=dict(matchLabels=label), policyTypes=["Ingress", "Egress"],
                        egress=[{"to": [{"ipBlock": {"cidr": ip + "/32"}}],
                                 "ports": [{"protocol": "TCP", "port": port}]}
                                for ip, port in [(svc, 443), (endpoint, 6443)]]))
program = """
import hashlib,json,pathlib,subprocess,sys,zipfile
p=pathlib.Path('/code/source.zip')
assert hashlib.sha256(p.read_bytes()).hexdigest()==sys.argv[1]
zipfile.ZipFile(p).extractall('/work/src')
cmd=[sys.executable,'-B','/work/src/arc','--home','/work/state']
subprocess.run(cmd+['setup','scoped-edit-cpu','--executor','k3s','--jobs','1'],check=True)
subprocess.run(cmd+['job','Exercise the registered edit','scoped-edit-cpu','synthetic-edit@1'],check=True)
for f in sorted(pathlib.Path('/work/state').glob('edit-*/*.json')):
 if f.name in ('metrics.json','verdict.json','candidate.json','terminal.json'):
  print(f.name,f.read_text())
"""
container = dict(name="controller", image=IMAGE, imagePullPolicy="IfNotPresent",
                 command=["python","-I","-B","-c",program,PIN], resources=dict(
                     requests=dict(cpu="100m",memory="96Mi"),limits=dict(cpu="500m",memory="256Mi")),
                 securityContext=dict(readOnlyRootFilesystem=True,allowPrivilegeEscalation=False,
                                      capabilities=dict(drop=["ALL"])),
                 volumeMounts=[dict(name=n,mountPath=p,readOnly=n!="work") for n,p in
                               [("api","/run/arc-api"),("code","/code"),("work","/work")]])
pod = dict(serviceAccountName="arc-k3s-dispatch",automountServiceAccountToken=False,
           enableServiceLinks=False,restartPolicy="Never",containers=[container],
           hostAliases=[dict(ip=svc,hostnames=["kubernetes.default.svc"])],
           securityContext=dict(runAsNonRoot=True,runAsUser=65532,fsGroup=65532,
                                seccompProfile=dict(type="RuntimeDefault")),
           volumes=[dict(name="work",emptyDir=dict(sizeLimit="32Mi")),
                    dict(name="code",configMap=dict(name=name)),
                    dict(name="api",projected=dict(sources=[
                        dict(serviceAccountToken=dict(expirationSeconds=600,path="token")),
                        dict(configMap=dict(name="kube-root-ca.crt",items=[dict(key="ca.crt",path="ca.crt")]))]))])
job = dict(apiVersion="batch/v1",kind="Job",metadata=meta,spec=dict(backoffLimit=0,
           activeDeadlineSeconds=180,ttlSecondsAfterFinished=300,
           template=dict(metadata=dict(labels=label),spec=pod)))
for obj in (cfg,policy,job):
    Path(obj["kind"]+".json").write_text(json.dumps(obj))
