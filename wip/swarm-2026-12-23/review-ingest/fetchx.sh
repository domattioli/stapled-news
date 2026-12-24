#!/bin/bash
# Real script as a process, network functions replaced. $1 = tree
D=$S/d/fx; run(){ OUT_DIR=$D CORPUS_STORE=$2 python - "$1" <<'P'
import sys,runpy,importlib.util
s=importlib.util.spec_from_file_location('f',sys.argv[1]+'/scripts/fetch_us_news.py'); f=importlib.util.module_from_spec(s); s.loader.exec_module(f)
def no(*a,**k): raise AssertionError('network')
f._get=no; f.fetch_gdelt=lambda d,r:{}; f.probe_hf=lambda r:None
f.fetch_rss=lambda r:{'u1':('a.com','new title','u1','2026-12-01','rss'),'u9':('a.com','nine','u9','2026-12-01','rss')}; f.fetch_google_news=lambda r:{}
f.main()
P
}
n(){ python -c "import gzip,csv;print(len(list(csv.DictReader(gzip.open('$1','rt')))),'rows')" 2>&1 | tail -1; }
mk(){ rm -rf $D; mkdir -p $D; python -c "
import gzip,csv
w=csv.writer(gzip.open('$D/headlines.csv.gz','wt')); w.writerow(['domain','title','url','seendate','source'])
[w.writerow(['a.com',f'title {i} {hash(i*7919)}',f'u{i}','2026-05-01','rss']) for i in range(5000)]"; }
rm -rf $D; run $1 git 2>/dev/null; echo "first run rc=$? $(n $D/headlines.csv.gz)"
mk; run $1 git; echo "normal rc=$? $(n $D/headlines.csv.gz) $(zcat $D/headlines.csv.gz | grep ',u1,')"
mk; head -c 20000 $D/headlines.csv.gz > $D/x; mv $D/x $D/headlines.csv.gz; h=$(md5sum < $D/headlines.csv.gz); run $1 git 2>&1 | cut -c1-170; echo "truncated rc=${PIPESTATUS[0]} unchanged=$([ "$h" = "$(md5sum < $D/headlines.csv.gz)" ] && echo yes || echo no)"
mk; : > $D/headlines.csv.gz; run $1 git 2>/dev/null; echo "empty file rc=$? size $(stat -c %s $D/headlines.csv.gz)"
mk; : > $D/headlines.csv.gz; run $1 supabase 2>/dev/null; echo "supabase, damaged git file rc=$? latest $(n $D/fetch-latest.csv.gz)"; ls $D
