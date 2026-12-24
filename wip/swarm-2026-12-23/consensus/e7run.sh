#!/bin/bash
# e7run.sh <src> <db> <out>
. /tmp/claude-0/s/719612208334/scratchpad/bin/env.sh; export PYTHONPATH=$1; ulimit -v ${4:-9000000}
exec timeout 1500 python -c '
import resource,runpy,sys,time
t=time.time(); sys.argv=sys.argv[1:]
try: runpy.run_path(sys.argv[0],run_name="__main__")
finally: print("TIME %.1f s, PEAK %.0f MB"%(time.time()-t,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024),flush=True)
' $S/base/scripts/refresh_us_consensus.py $2 $3 2>&1
