import os,shutil
S=os.environ["S"]; p=S+"/c/sf.db"; shutil.copy(S+"/c/loaded.db",p)
from stapled.db import connect
from stapled.extract.framing import update_all_framing
c=connect(p); c.execute("PRAGMA synchronous=OFF"); c.execute("CREATE INDEX IF NOT EXISTS t ON claim(article_id)")
print(update_all_framing(c),update_all_framing(c))
c.execute(f"ATTACH '{S}/c/ext2.db' AS b")
print("rows differing from development result:",c.execute("select count(*) from main.claim x join b.claim y on x.id=y.id where (x.hedging,x.certainty,x.valence,x.attribution) is not (y.hedging,y.certainty,y.valence,y.attribution)").fetchone()[0])
c.close(); os.remove(p)
