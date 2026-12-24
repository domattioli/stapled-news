# source from inside your worktree root
S=/tmp/claude-0/s/719612208334/scratchpad
export PATH=$S/venv/bin:$S/bin:$PATH
export PYTHONPATH=$(git rev-parse --show-toplevel)/src
export MPLBACKEND=Agg OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
