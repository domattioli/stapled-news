import sys, json, sqlite3, tempfile, os
import stapled; print(stapled.__file__)
from stapled.align.cluster import _normalize_claim_text as n
print([n("", "", "", t) for t in ["House passes Russia bill, focus on virus", "The U.S. and US talks", "Justice Department sues", "DOJ sues"]])
from typer.testing import CliRunner
from stapled.cli import app
r=CliRunner()
d=tempfile.mkdtemp(dir=os.environ.get("S"))
def run(*a):
    x=r.invoke(app,list(a)); print(a, "exit",x.exit_code); print("  out:",x.stdout.strip()); print("  err:",x.stderr.strip()); return x
db=d+"/t.db"
run("infer","--real","--db",db,"--json")
run("infer","--synthetic","--corpus","1","--db",db,"--json")
run("status","--db",db)
import typer; print(typer.Exit.__mro__)
