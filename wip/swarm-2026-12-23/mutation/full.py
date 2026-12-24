import json, os, re, subprocess, sys, pathlib, collections
sys.argv=[sys.argv[0]]+[sys.argv[1]]
ROOT=pathlib.Path(sys.argv[1])
sys.path.insert(0, os.path.dirname(__file__))
from mutate import M
rows=[json.loads(l) for f in ("abcd.jsonl","f.jsonl") for l in open(os.path.join(os.path.dirname(__file__),f))]
todo=[r["n"] for r in rows if r["res"] in ("SURVIVED","NOTESTS")]
env=dict(os.environ, PYTHONPATH=str(ROOT/"src"), PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="1")
def apply(n):
    owner, rel, old, new, nth, desc = M[n]
    p=ROOT/"src/stapled"/rel; src=p.read_text(); idx=-1
    for _ in range(nth): idx=src.index(old, idx+1)
    p.write_text(src[:idx]+new+src[idx+len(old):]); return p, src
def run(args, heavy):
    cmd=(["heavy"] if heavy else [])+["pytest","-q","-p","no:cacheprovider","--deselect","tests/unit/test_experiments_runner.py::test_provenance_fields",*args]
    r=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,text=True)
    f=[m.group(1) for m in re.finditer(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M)]
    return r.returncode, f, r.stdout.splitlines()[-1:]
out=open(os.path.join(os.path.dirname(__file__),"full.jsonl"),"w")
rc,f,t=run(["-n","2"],True); print(json.dumps({"baseline":rc,"failed":f,"tail":t}),file=out,flush=True)
byfile=collections.defaultdict(list)
for n in todo: byfile[M[n][1]].append(n)
while any(byfile.values()):
    batch=[v.pop(0) for v in byfile.values() if v]
    saved=[apply(n) for n in batch]
    rc,failed,t=run(["-n","2"],True)
    for p,s in saved: p.write_text(s)
    print(json.dumps({"batch":batch,"rc":rc,"failed":failed,"tail":t}),file=out,flush=True)
    for n in batch:
        res="SURVIVED"; by=[]
        if failed:
            p,s=apply(n)
            try: rc1,by,_=run(sorted(set(failed)),False)
            finally: p.write_text(s)
            if rc1: res="killed"
        print(json.dumps({"n":n,"owner":M[n][0],"file":M[n][1],"desc":M[n][5],"res":res,"by":by[:2]}),file=out,flush=True)
