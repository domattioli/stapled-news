import sys, time, collections, numpy as np
from stapled.experiments import e2_syndication as e2
from stapled.ingest.dedup import dedup_articles
import inspect
src=inspect.getsource(e2._perturb_text)
fixed=src.replace("words[pos] = words[pos] + modifier","words[pos] = words[pos] + ' ' + modifier"); assert fixed!=src
sc=e2._load_synth_config("configs/synth-baseline.yml")
# text length
for name in ("current","spaced"):
    if name=="spaced": exec(fixed,e2.__dict__)
    share=[]
    orig=e2.dedup_articles
    def spy(conn):
        r=orig(conn)
        row=conn.execute("select count(*), sum(dedup_cluster_id is not null) from article where url like '%dup=%'").fetchone(); share.append(row[1]/row[0]); return r
    e2.dedup_articles=spy
    t=time.time()
    for m in (10,20):
        rh=collections.defaultdict(list)
        for s in range(10):
            for r in e2._run_seed(s,42,sc,m,"perturbed"): rh[r["dedup"]].append(r["rho"])
        print(name,m,{k:round(float(np.mean(v)),3) for k,v in rh.items()},"dups clustered",round(float(np.mean(share[-10:])),3),round(time.time()-t,1),flush=True)
    e2.dedup_articles=orig
