import sys,time; sys.path.insert(0,'/tmp/claude-0/s/719612208334/scratchpad/A')
import sim, sqlite3; from stapled.infer.model import RunConfig
m=sim.load(sim.S+'/dev/em_dev.py','e'); c=sqlite3.connect(sim.S+'/db/al.db')
t=time.time(); cbe=m._load_claims_by_event(c,None,is_real=True); cbe={e:l for e,l in cbe.items() if len({x['outlet_id'] for x in l})>=2}
ol=sorted({x['outlet_id'] for l in cbe.values() for x in l}); print(len(cbe),len(ol),time.time()-t)
t=time.time(); r=m._run_em_single(cbe,ol,{o:i for i,o in enumerate(ol)},RunConfig(max_iter=1),42); print('1 iter',time.time()-t)
