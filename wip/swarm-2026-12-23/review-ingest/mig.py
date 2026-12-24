import sqlite3,sys,os,shutil,stat,subprocess
D=sys.argv[1]; from stapled.db import connect
p=D+'/old.db'
for x in (p,p+'-wal',p+'-shm'):
    if os.path.exists(x): os.remove(x)
subprocess.check_call([sys.executable,'-c',f"from stapled.db import connect; c=connect({p!r}); c.execute(\"insert into outlet(name) values('a.com')\"); c.execute(\"insert into article(outlet_id,url,title,body,ingest_status) values(1,'u','t','b','ok')\"); c.commit(); c.close()"],env={**os.environ,'PYTHONPATH':os.environ['S']+'/base/src'})
v=lambda c:[r[0] for r in c.execute('select version from schema_migrations')]
raw=sqlite3.connect(p); print('old versions',v(raw)); raw.close()
for i in range(2):
    c=connect(p); print('open',i+1,v(c),sorted(r[0] for r in c.execute("select name from sqlite_master where type='index' and name like 'idx_article_url' or name like 'idx_claim_%'")),c.execute('select count(*) from article').fetchone()[0]); c.close()
c=connect(p)
for q in ("select id from article where url='u'","select id from claim where article_id=1","select id from claim where event_id=1"): print('  ',[r[3] for r in c.execute('explain query plan '+q)])
c.close(); print('old code opens new db:',subprocess.run([sys.executable,'-c',f"from stapled.db import connect; print(connect({p!r}).execute('select count(*) from article').fetchone()[0])"],env={**os.environ,'PYTHONPATH':os.environ['S']+'/base/src'},capture_output=True,text=True).stdout.strip())
