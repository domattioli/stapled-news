import csv,gzip,collections,time,sys
from stapled.ingest.dedup import _simhash,_hamming_distance,_get_band_bits,_normalize_text
rows=list(csv.DictReader(gzip.open(sys.argv[1],"rt",encoding="utf-8",newline="")))
print("rows",len(rows))
print("url max len",max(len(r["url"].encode()) for r in rows), sum(len(r["url"].encode())>2704 for r in rows))
print("dup url",len(rows)-len({r["url"] for r in rows}))
print("seendate shapes",collections.Counter("".join("9" if c.isdigit() else c for c in r["seendate"]) for r in rows).most_common(8))
print("source",collections.Counter(r["source"] for r in rows))
import re
print("entity titles",sum(bool(re.search(r"&(amp|#\d+|#x[0-9a-f]+|quot|lt|gt|apos|nbsp|rsquo|lsquo);",r["title"],re.I)) for r in rows), collections.Counter(r["source"] for r in rows if re.search(r"&(amp|#\d+|#x[0-9a-f]+|quot|lt|gt|apos|nbsp);",r["title"],re.I)))
print("tags in titles",sum("<" in r["title"] for r in rows))
print("same (domain,title) multi url rows",len(rows)-len({(r["domain"],r["title"]) for r in rows}))
t=time.time()
H=[_simhash(r["title"]) for r in rows]; print("hash time",time.time()-t)
W=[len(_normalize_text(r["title"]).split()) for r in rows]
print("words<5",sum(w<5 for w in W),"empty norm",sum(w==0 for w in W), "word hist",sorted(collections.Counter(min(w,20) for w in W).items()))
b=collections.defaultdict(list)
for i,h in enumerate(H):
    for k in range(4): b[(k,_get_band_bits(h,k))].append(i)
sz=sorted((len(v) for v in b.values()),reverse=True); print("top buckets",sz[:10],"pairs",sum(s*(s-1)//2 for s in sz))
# distinct-hash
hh=collections.defaultdict(list)
for i,h in enumerate(H): hh[h].append(i)
print("distinct hashes",len(hh))
for h,v in sorted(hh.items(),key=lambda kv:-len(kv[1]))[:15]: print(len(v),len({rows[i]["domain"] for i in v}),rows[v[0]]["title"][:90])
