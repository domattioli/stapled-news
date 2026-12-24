import sys,time,resource,json
from stapled.experiments.e7_consensus import run
t=time.time(); r=run({"db_path":sys.argv[1],"min_outlets":int(sys.argv[3])},42,sys.argv[2])
print(sys.argv[2],"sec",round(time.time()-t,1),"MB",resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024); print({k:v for k,v in r.get("metrics",{}).items() if not isinstance(v,(list,dict))})
