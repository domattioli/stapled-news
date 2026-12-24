import importlib.util, pathlib, sys, os, json, numpy as np, tempfile
W='/home/user/stapled-news/.claude/worktrees/agent-ab0a29cd5270f6b6d'
def load(p,n):
    sys.path.insert(0,W+'/scripts'); s=importlib.util.spec_from_file_location(n,p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
T=load(W+'/tests/unit/test_ab_reliability.py','t'); ab=T.ab
# 1 restarts identical
from stapled.infer.em import _run_em_single
from stapled.infer.model import RunConfig
ev=T._simulated_events(80)
tr={e:[c for c in cl if c['outlet_id'] not in T.PANEL] for e,cl in ev.items()}
o=sorted({c['outlet_id'] for cl in tr.values() for c in cl}); ix={x:i for i,x in enumerate(o)}
rs=[_run_em_single(tr,o,ix,RunConfig(),seed=42+r) for r in range(5)]
print('distinct restart fits', len({r['sens'].tobytes()+r['spec'].tobytes() for r in rs}), 'll', {r['log_likelihood'] for r in rs})
# 2 PR script on dev code: one-outlet corroboration, ties
os.chdir(tempfile.mkdtemp(dir='/tmp/claude-0/s/719612208334/scratchpad/e'))
ev=T._simulated_events(60)
for e in list(range(101,141)):
    ev[e]=T._claims((1,1),(2,0),(10,1),(10,0))   # tied panel, ONE other outlet with two articles
conn=T._database(pathlib.Path('stapled.db'),ev)
conn.executemany("INSERT INTO outlet_external_label (domain, fact, bias, source) VALUES (?, 'high','c','t')",[(f'o{x}.com',) for x in T.PANEL]); conn.commit(); conn.close()
pr=load('/tmp/claude-0/s/719612208334/scratchpad/e/prcheck/pr40_script.py','pr'); pr.main()
d=json.load(open('results_us/ab_test_reliability_pyramid.json'))
bad=[r for r in d['per_event'] if r['event_id']>100]; print('PR version scores one-outlet, tied-panel events:',len(bad), bad[:1])
# 3 positive control across simulation seeds
ok=0
for s in range(10):
    r=ab.run_split(T._simulated_events(seed=s),T.PANEL,restarts=1); i=ab.analyze_contested(r['per_event'])['percentile_interval']; ok+=i[0]>0
print('positive control interval above zero in',ok,'of 10')
