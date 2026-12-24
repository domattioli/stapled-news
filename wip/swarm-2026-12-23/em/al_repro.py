import sys; sys.path[:0]=['/tmp/claude-0/s/719612208334/scratchpad/A']
import sim, sqlite3; from stapled.db import connect
H=["Senate passes the infrastructure bill, sending it to Biden","Senate passes the infrastructure bill, sending it to Biden!","Supreme Court hears arguments on abortion pill access","Trump: tariffs on China will rise","Trump tariffs on China will rise, he says"]
H2=["Senate passes the infrastructure bill, sending it to Biden","Hurricane hits Florida coast; thousands flee","Hurricane hits Florida coast, thousands flee"]
def ins(c,h,k):
    ids=[]
    for i,t in enumerate(h):
        o=c.execute("INSERT INTO outlet(name) VALUES(?)",(f"o{k}{i}",)).lastrowid; a=c.execute("INSERT INTO article(outlet_id,url,title) VALUES(?,?,?)",(o,f"u{k}{i}",t)).lastrowid
        ids.append(c.execute("INSERT INTO claim(article_id,action,object) VALUES(?,'occurred',?)",(a,t)).lastrowid)
    return ids
for nm,p in (('dev','/dev/align_dev.py'),('pr','/pr/align_pr.py'),('mine',None)):
    m=sim.load(sim.S+p if p else 'src/stapled/infer/align_incremental.py',nm); c=connect(':memory:')
    for k,h in enumerate((H,H2)):
        ids=ins(c,h,k); r=m.align_incremental(c,ids); print(nm,'batch',k+1,r,[c.execute('select event_id from claim where id=?',(i,)).fetchone()[0] for i in ids])
    print('   total events',c.execute('select count(*) from event').fetchone(),'n',[x[0] for x in c.execute('select n from event_centroid')])
