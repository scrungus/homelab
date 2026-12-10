"""Exercise the rendered Job image eligibility CEL against representative native finalization."""
import copy,sys,yaml
from celpy import Environment,json_to_cel
docs=yaml.safe_load_all(open(sys.argv[1]))
policy=next(v for v in docs if v and v.get("kind")=="ValidatingAdmissionPolicy" and v["metadata"]["name"]=="arc-templates")
variables=policy['spec']['variables']
env=Environment()
program=env.program(env.compile(next(v['expression'] for v in variables if v['name']=='jevJobName')))
gc="system:serviceaccount:kube-system:generic-garbage-collector"
name="jev-grader-00000000-0000-4000-8000-000000000001"
old=dict(metadata=dict(uid='one',name=name,deletionTimestamp="2026-12-10T07:23:51Z",finalizers=["foregroundDeletion","keep.me"]),spec=dict(parallelism=1))
new=copy.deepcopy(old);new['metadata']['finalizers']=['keep.me']
def check(label,after=new,before=old,who=gc,op='UPDATE',want=False):
    r=dict(userInfo=dict(username=who),operation=op,subResource='')
    result=program.evaluate({k:json_to_cel(v) for k,v in dict(object=after,oldObject=before,request=r).items()})
    assert (str(result)==name)==want,label
    print(label)
check('native removal preserves other finalizer',want=True)
single=copy.deepcopy(old);single['metadata']['finalizers']=['foregroundDeletion']
empty=copy.deepcopy(new);del empty['metadata']['finalizers']
check('native last removal',empty,single,want=True)
check('wrong identity',who='arc-user')
check('create',op='CREATE',before=None)
check('changed workload',dict(new,spec=dict(parallelism=2)))
before=copy.deepcopy(old);del before['metadata']['deletionTimestamp']
check('non-deleting',before=before)
check('removed additional finalizer',empty)
check('added annotation',dict(new,metadata=dict(new['metadata'],annotations={'x':'y'})))
check('dispatcher still allowed',op='CREATE',before=None,who='system:serviceaccount:arc-controller:arc-k3s-dispatch',want=True)
