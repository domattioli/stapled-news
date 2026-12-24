import sqlite3,yaml
from stapled.db import _apply_migrations
from stapled.synth.generator import generate; from stapled.synth.validate import validate
from stapled.extract.framing import update_all_framing
c=sqlite3.connect(":memory:"); c.row_factory=sqlite3.Row; _apply_migrations(c)
k=generate(c,yaml.safe_load(open("configs/synth-baseline.yml")),42); print("before",validate(c,k)["status"],tuple(c.execute("select round(avg(certainty),3),round(min(certainty),3),round(avg(abs(valence)),3) from claim").fetchone()))
print(update_all_framing(c)); print("after",validate(c,k),tuple(c.execute("select avg(certainty),min(certainty),avg(abs(valence)) from claim").fetchone()))
