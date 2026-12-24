#!/bin/bash
. /tmp/claude-0/s/719612208334/scratchpad/bin/env.sh
export PYTHONPATH=$S/base/src; ulimit -v 11000000
time timeout 1500 python -m stapled.cli realign-embed --db $S/D/e7.db --max-block-size ${1:-0}; echo "REALIGN rc=$?"
