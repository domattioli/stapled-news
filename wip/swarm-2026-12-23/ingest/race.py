import multiprocessing as mp, tempfile, os, sys, collections
def w(p,b,q):
    from stapled.db import connect
    b.wait()
    try: connect(p).close(); q.put("ok")
    except Exception as e: q.put(f"{type(e).__name__}: {e}")
if __name__=="__main__":
    c=collections.Counter()
    for t in range(15):
        p=os.path.join(tempfile.mkdtemp(),"x.db"); b=mp.Barrier(4); q=mp.Queue()
        ps=[mp.Process(target=w,args=(p,b,q)) for _ in range(4)]; [x.start() for x in ps]; [c.update([q.get()]) for _ in ps]; [x.join() for x in ps]
    print(c)
