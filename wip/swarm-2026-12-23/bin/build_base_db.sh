#!/bin/bash
# Baseline DBs from unmodified development code + temporary indexes (dropped after), scratch only.
S=/tmp/claude-0/s/719612208334/scratchpad
cd $S/base && . $S/bin/env.sh
ulimit -v 11000000
D=$S/db/work.db
rm -f $S/db/work.db* 
cp $S/c/loaded.db $D && chmod u+w $D
sqlq() { python - "$D" "$1" <<'PY'
import sqlite3,sys
c=sqlite3.connect(sys.argv[1]); c.executescript(sys.argv[2]); c.commit(); c.close()
PY
}
sqlq "CREATE INDEX tmp_c_a ON claim(article_id); CREATE INDEX tmp_c_e ON claim(event_id);"
time python -m stapled.cli extract --db $D; echo "EXTRACT rc=$?"
sqlq "PRAGMA wal_checkpoint(TRUNCATE);"
cp $D $S/db/x.db; python - $S/db/x.db <<'PY'
import sqlite3,sys
c=sqlite3.connect(sys.argv[1]); c.executescript("DROP INDEX tmp_c_a; DROP INDEX tmp_c_e; PRAGMA wal_checkpoint(TRUNCATE);"); c.close()
PY
mv $S/db/x.db $S/db/base_loaded.db; chmod a-w $S/db/base_loaded.db; echo LOADED_READY
time timeout 1500 python -m stapled.cli align-cmd --db $D; echo "ALIGN rc=$?"
sqlq "DROP INDEX tmp_c_a; DROP INDEX tmp_c_e; PRAGMA wal_checkpoint(TRUNCATE);"
mv $D $S/db/base_aligned.db; chmod a-w $S/db/base_aligned.db; echo ALIGNED_READY
python - <<'PY'
import sqlite3
for f in ("base_loaded.db","base_aligned.db"):
    c=sqlite3.connect(f"file:/tmp/claude-0/s/719612208334/scratchpad/db/{f}?mode=ro&immutable=1",uri=True)
    print(f,[ (t,c.execute(f"select count(*) from {t}").fetchone()[0]) for t in ("article","outlet","claim","event")], c.execute("select count(*) from claim where event_id is null").fetchone())
PY
