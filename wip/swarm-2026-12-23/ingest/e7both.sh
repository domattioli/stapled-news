S=/tmp/claude-0/s/719612208334/scratchpad; cd $S/b/review-d; . $S/bin/env.sh; ulimit -v 6000000
PYTHONPATH=$S/b/review-d/src heavy python $S/b/e7go.py $S/b/aligned.db $S/b/out_d 5
PYTHONPATH=$S/base/src heavy python $S/b/e7go.py $S/b/aligned.db $S/b/out_base 5
