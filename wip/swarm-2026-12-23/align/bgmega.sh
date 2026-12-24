ulimit -v 7000000
PYTHONPATH=$S/base/src heavy timeout 1500 python $S/c/mega.py 2026-10-01 2026-11-01 300 base
PYTHONPATH=$S/c/snap/src heavy timeout 1500 python $S/c/mega.py 2026-10-01 2026-11-01 300 mine
PYTHONPATH=$S/base/src heavy timeout 2400 python $S/c/mega.py 2026-05-01 2026-12-01 300 base_full
PYTHONPATH=$S/c/snap/src heavy timeout 2400 python $S/c/mega.py 2026-05-01 2026-12-01 300 mine_full
