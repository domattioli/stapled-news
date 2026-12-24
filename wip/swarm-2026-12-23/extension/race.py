import sqlite3,threading,shutil,sys,os,tempfile,time
from pathlib import Path
from stapled.experiments.runner import copy_db
def old(src,dst):
    shutil.copy(src,dst)
    if Path(f"{src}-wal").exists(): shutil.copy(f"{src}-wal",f"{dst}-wal")
for name,fn in (("old",old),("new",copy_db)):
    d=tempfile.mkdtemp(dir=os.environ["S"]+"/F"); src=d+"/s.db"; c=sqlite3.connect(src); c.execute("PRAGMA journal_mode=WAL"); c.execute("create table a(x)"); c.execute("create table b(x)"); c.execute("create table pad(x)"); c.executemany("insert into pad values (zeroblob(1000000))",[()]*40); c.commit(); c.execute("PRAGMA wal_checkpoint(TRUNCATE)"); c.close()
    done=[0]; stop=False
    def w():
        c=sqlite3.connect(src,timeout=30)
        while not stop:
            with c: c.execute("insert into a values (zeroblob(3000))"); c.execute("insert into b values (zeroblob(3000))")
            done[0]+=1
            if done[0]%3==0: c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.close()
    t=threading.Thread(target=w); t.start(); bad=lost=0; t0=time.time()
    for k in range(60):
        before=done[0]; dst=f"{d}/c{k}.db"
        try:
            fn(src,dst); q=sqlite3.connect(dst); ok=q.execute("pragma quick_check").fetchone()[0]=="ok"; a,b=[q.execute(f"select count(*) from {x}").fetchone()[0] for x in "ab"]; q.close(); os.remove(dst)
            bad+= (not ok) or a!=b; lost+= a<before
        except sqlite3.DatabaseError as e: bad+=1
    stop=True; t.join(); print(name,"broken",bad,"lost commits",lost,"of 60",round(time.time()-t0,2),"s rows",done[0]); shutil.rmtree(d)
