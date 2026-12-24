import sys,os,tempfile,json
from typer.testing import CliRunner
from stapled.cli import app
d=tempfile.mkdtemp(dir=os.environ["S"]+"/c"); db=d+"/a.db"
def r(*a,j=True):
    x=CliRunner().invoke(app,[*a,*(["--db",db] if "--db" not in a and a[0]!="atomic" else []),*(["--json"] if j else [])])
    print("$"," ".join(a).replace(d,"D"),"-> exit",x.exit_code,"|",x.stdout.strip()[:330].replace(d,"D"), "| ERR", x.stderr.strip()[-160:].replace("\n"," / ") if not x.stdout else "", "| EXC "+repr(x.exception)[:120] if x.exception and not isinstance(x.exception,SystemExit) else "")
r("synth","validate","--corpus","99")
r("synth","generate","--config","configs/synth-baseline.yml")
r("synth","generate","--config","configs/synth-baseline.yml","--seed","43")
r("infer","--synthetic","--corpus","1")
r("synth","validate","--corpus","1")
r("infer","--synthetic","--corpus","1"); r("infer","--synthetic"); r("infer")
r("score","--run","1"); r("score","--run","9")
r("export","--run","1","--out",d+"/o"); r("export","--run","9","--out",d+"/o9"); print(os.path.exists(d+"/o9"))
r("infer","--real"); 
r("infer","--real","--event-ids","5")
r("dedup"); r("extract"); r("align-cmd"); r("realign-embed"); r("train-report","--out-dir",d+"/docs"); r("status",j=False)
r("train-stream","--source","file:///nonexistent.csv"); r("train-stream","--source","file://"+d+"/x.csv","--kind","bogus")
for a in (["atomic","evaluate","--pilot","1","--heldout","1","--adjudicated","1","{bad"],["atomic","estimator","--primary-improvement",".1","[bad"],["atomic","reproduce","{bad"],["atomic","match","{bad","--event-id","e","--aspect","a"],["atomic","extract","Senate passes bill"]): r(*a,j=False)
r("--version",j=False) if False else None
import shutil; shutil.rmtree(d)
