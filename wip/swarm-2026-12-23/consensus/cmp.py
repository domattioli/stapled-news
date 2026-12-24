import json,sys
from scipy.stats import spearmanr
D='/tmp/claude-0/s/719612208334/scratchpad/D/'
a,b=[json.load(open(D+x+'/consensus.json')) for x in sys.argv[1:3]]
for n,d in (('base',a),('mine',b)):
    print(n,'corpus',d['corpus']['n_events'],d['corpus']['n_articles'],'ranked',len(d['ranking']))
    print('  camps',{k:(round(g['mean_distance'],4),round(g['ci_low'],4),round(g['ci_high'],4)) for k,g in d['lean_breakdown']['groups'].items()})
    l=d['consensus_lean']; print('  axis',{k:l.get(k) for k in ('mean_position','ci_low','ci_high','mean_separation','n_events_scored')})
    print('  v1',{k:round(v,4) if isinstance(v,float) else v for k,v in d['validation']['v1_planted'].items()}); print('  v2',d['validation']['v2_split_half'])
    r=d['regional_impact']; print('  regional',r['mean_drift_rated'],r['mean_drift_unrated'],r['pct_unrated'])
    print('  top5',[(x['outlet'],round(x['mean_distance'],3),x['n_articles']) for x in d['ranking'][:5]],'bottom3',[(x['outlet'],round(x['mean_distance'],3)) for x in d['ranking'][-3:]])
ra={x['outlet']:(i,x['mean_distance']) for i,x in enumerate(a['ranking'])}; rb={x['outlet']:(i,x['mean_distance']) for i,x in enumerate(b['ranking'])}
k=[o for o in ra if o in rb]; dd=[abs(ra[o][1]-rb[o][1]) for o in k]; dr=sorted(abs(ra[o][0]-rb[o][0]) for o in k)
print('rank rho',spearmanr([ra[o][1] for o in k],[rb[o][1] for o in k])[0],'mean |d dist|',sum(dd)/len(dd),'max',max(dd),'median rank move',dr[len(dr)//2],'max',dr[-1])
