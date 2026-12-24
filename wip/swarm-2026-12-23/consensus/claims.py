import json,sys,sqlite3,collections,numpy as np
from scipy.stats import spearmanr
import stapled.analyze.consensus_distance as cd
b=json.load(open('docs/data/consensus_us.json')); r=b['ranking']
o={'left':-2,'lean-left':-1,'center':0,'lean-right':1,'right':2}
print('ranking keys',list(r[0]))
rated=[x for x in r if x['outlet'] in cd.PANEL_LEAN5]
for lo in (1,10,30):
    q=[x for x in rated if x['n_articles']>=lo]
    print('PUBLISHED rated n>=%d'%lo,len(q),'rho lean/dist',spearmanr([o[cd.PANEL_LEAN5[x['outlet']]] for x in q],[x['mean_distance'] for x in q]),'|lean|',spearmanr([abs(o[cd.PANEL_LEAN5[x['outlet']]]) for x in q],[x['mean_distance'] for x in q]))
print('PUBLISHED rho n_articles/dist',spearmanr([x['n_articles'] for x in r],[x['mean_distance'] for x in r]))
# wire share: titles run by >=2 outlets in the whole corpus
c=sqlite3.connect('file:%s?mode=ro'%sys.argv[1],uri=True)
rows=c.execute("select a.title,o.name from article a join outlet o on o.id=a.outlet_id where a.title is not null").fetchall()
outs=collections.defaultdict(set)
for t,n in rows: outs[cd.normalize_headline(t)].add(n)
tot=collections.Counter(); wire=collections.Counter()
for t,n in rows: tot[n]+=1; wire[n]+=len(outs[cd.normalize_headline(t)])>=2
print('corpus wire share %.3f'%(sum(wire.values())/sum(tot.values())))
for lo in (1,10,30,100):
    q=[x for x in r if x['n_articles']>=lo and tot[x['outlet']]]
    print('PUBLISHED dist vs corpus wire share n>=%d'%lo,len(q),spearmanr([wire[x['outlet']]/tot[x['outlet']] for x in q],[x['mean_distance'] for x in q]))
top=[x for x in r[:20]]; bot=r[-20:]
f=lambda q:np.mean([wire[x['outlet']]/tot[x['outlet']] for x in q if tot[x['outlet']]])
print('mean wire share nearest 20 %.3f farthest 20 %.3f all %.3f'%(f(top),f(bot),f(r)))
print('nearest',[(x['outlet'],x['n_articles'],round(wire[x['outlet']]/max(1,tot[x['outlet']]),2)) for x in top[:12]])
