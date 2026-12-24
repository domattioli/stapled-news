from typer.testing import CliRunner
from stapled.cli import app
for a in (["match",'{"a":1}',"--event-id","e","--aspect","a"],["match",'[]',"--event-id","e","--aspect","a"],["match",'{"atoms":[{"x":1}]}',"--event-id","e","--aspect","a"],["summarize",'{"a":1}'],["summarize",'[1]'],["profile","--outlet","o","--family","f",'{"a":1}','[1]'],["evaluate","--pilot","1","--heldout","1","--adjudicated","1","{bad"],["evaluate","--pilot","1","--heldout","1","--adjudicated","1",'{"a":NaN}'],["estimator","--primary-improvement",".1","[bad"],["reproduce","{bad"]):
    x=CliRunner().invoke(app,["atomic",*a]); print(a,x.exit_code,x.stdout[:100].strip(),"|",x.stderr[:100].strip(),"|",repr(x.exception)[:100])
