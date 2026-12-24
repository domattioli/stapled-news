import sys,json,os,tempfile,warnings
sys.path.insert(0,'tests/unit')
from test_consensus_distance import _add_story
from stapled.db import connect
from stapled.experiments import e7_consensus
cases={'no events':[], 
'one camp':[[(o,f'Senate passes bill {o}') for o in ('nytimes.com','cnn.com','npr.org')]],
'unrated only':[[(o,f'Senate passes bill {o}') for o in ('a.com','b.com','c.com')]],
'empty titles':[[(o,'') for o in ('nytimes.com','foxnews.com','apnews.com')],[(o,f'Senate passes bill {o}') for o in ('nytimes.com','foxnews.com','apnews.com')]],
'punctuation only':[[(o,'!!') for o in ('nytimes.com','foxnews.com','apnews.com')],[(o,f'Senate passes bill {o}') for o in ('nytimes.com','foxnews.com','apnews.com')]],
'all same':[[(o,'Same words') for o in ('nytimes.com','foxnews.com','apnews.com')]]*1,
'one real, one nonlatin':[[(o,'特朗普 新闻') for o in ('nytimes.com','foxnews.com','apnews.com')],[(o,f'Senate passes bill {o}') for o in ('nytimes.com','foxnews.com','apnews.com')]]}
for n,st in cases.items():
    d=tempfile.mkdtemp(dir=os.environ['S']+'/D')
    c=connect(d+'/x.db')
    for i,a in enumerate(st,1): _add_story(c,i,a)
    c.close()
    try:
        r=e7_consensus.run({'db_path':d+'/x.db','quick':True},seed=1,out_dir=d+'/o')
        t=open(d+'/o/consensus.json').read()
        bad=[]; json.loads(t,parse_constant=lambda x:bad.append(x))
        b=json.loads(t); print(f'{n:24s} ok NaN={bad} dists={[round(x["mean_distance"],3) for x in b["ranking"]]} v={b["validation"]["v2_split_half"]["gate_pass"]},{b["validation"]["v1_planted"]["gate_pass"]}', d)
    except Exception as e: print(f'{n:24s} {type(e).__name__}: {e}')
