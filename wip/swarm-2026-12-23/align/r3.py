import sqlite3,yaml,os
from stapled.db import _apply_migrations
from stapled.align.embed_align import realign_all
from stapled.synth.generator import generate; from stapled.synth.validate import validate
from stapled.infer.em import run_em; from stapled.infer.model import RunConfig
cfg=yaml.safe_load(open("configs/synth-baseline.yml"))
def db():
    c=sqlite3.connect(":memory:"); c.row_factory=sqlite3.Row; c.execute("PRAGMA foreign_keys=ON"); _apply_migrations(c); return c
def real(c,n=4):
    ids=[]
    for i in range(n):
        o=c.execute("INSERT INTO outlet(name) VALUES(?)",(f"r{i}",)).lastrowid
        a=c.execute("INSERT INTO article(outlet_id,url,title,body) VALUES(?,?,?,'b')",(o,f"u{i}","Senate passes budget bill")).lastrowid
        ids.append(c.execute("INSERT INTO claim(article_id,actor,action,object,certainty) VALUES(?,'Senate','occurred','passes budget bill',.7)",(a,)).lastrowid)
    c.commit(); return ids
def show(c): return dict(syn_events=c.execute("select count(*) from event where corpus_id is not null").fetchone()[0], syn_claims_on_syn_events=c.execute("select count(*) from claim c join article a on a.id=c.article_id join event e on e.id=c.event_id where a.corpus_id is not null and e.corpus_id is not null").fetchone()[0], real_aligned=c.execute("select count(*) from claim c join article a on a.id=c.article_id where a.corpus_id is null and event_id is not null").fetchone()[0])
def attempt(name,c):
    before=show(c)
    try: r=realign_all(c)
    except Exception as e: r=repr(e)
    print(name,before,"->",r,show(c),"in_tx",c.in_transaction)
c=db(); real(c); generate(c,cfg,42); attempt("synthetic, no run",c)
c=db(); real(c); k=generate(c,cfg,42); validate(c,k); c.execute("update corpus set validation_status='PASSED'"); run_em(c,k,RunConfig(max_iter=20,restarts=1)); attempt("synthetic with run",c)
c=db(); real(c); realign_all(c); run_em(c,None,RunConfig(max_iter=20,restarts=1),is_real=True); attempt("real run then realign",c); print(c.execute("select count(*) from run_event_result").fetchone()[0])
c=db(); real(c); realign_all(c); c.execute("insert into anchor(event_id,true_state) select id,1 from event"); c.commit(); attempt("anchored real event",c)
