import json,subprocess,sys,pathlib,os
W=pathlib.Path("/home/user/stapled-news/.claude/worktrees/agent-a79fdaf2ffb23b621"); T=pathlib.Path(sys.argv[1])
sys.argv=["x",str(T)]
from mutate import M, tests_for
rows=[json.loads(l) for l in open(os.path.dirname(__file__)+"/full.jsonl")]
env=dict(os.environ,PYTHONPATH=str(T/"src"),PYTHONDONTWRITEBYTECODE="1")
for r in rows:
    if r.get("res")!="SURVIVED" or r["owner"]!="F": continue
    o,rel,old,new,nth,d=M[r["n"]]; p=T/"src/stapled"/rel; src=p.read_text()
    if src.count(old)<nth: print(r["n"],rel,d,"NOMATCH (line changed by fix)"); continue
    i=-1
    for _ in range(nth): i=src.index(old,i+1)
    p.write_text(src[:i]+new+src[i+len(old):])
    x=subprocess.run(["python","-m","pytest","-x","-q","-p","no:cacheprovider",*tests_for(rel)],cwd=T,env=env,capture_output=True,text=True)
    p.write_text(src); print(r["n"],rel,d,"killed" if x.returncode else "SURVIVED",flush=True)
