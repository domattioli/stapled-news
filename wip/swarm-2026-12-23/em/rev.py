import sys,numpy as np
sys.path.insert(0,'tests/unit')
from test_em_inference import _database,_run
acc=[]
for seed in range(10):
    rng=np.random.default_rng(seed); ev=[]; st=[]
    for _ in range(200):
        s=int(rng.random()<.6)
        c=[(j,1-s if rng.random()<.95 else s,1.) for j in range(3)]+[(j,s if rng.random()<.9 else 1-s,1.) for j in range(3,11) if rng.random()<.1]
        ev.append(c); st.append(s)
    conn,_,eid=_database(ev); _,p1,_=_run(conn,restarts=1)
    acc.append(np.mean([(p1[eid[i]]>.5)==st[i] for i in range(200)]))
print('state accuracy mean',np.mean(acc),'min',min(acc),'max',max(acc))
