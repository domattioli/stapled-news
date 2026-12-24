import csv,gzip,html,hashlib,json,collections
rows=list(csv.DictReader(gzip.open("/tmp/claude-0/s/719612208334/scratchpad/corpus/headlines-2026-11-18.csv.gz","rt")))
seen=set(); out={"dev":[],"test":[]}
for r in rows:
    t=" ".join(html.unescape(html.unescape(r["title"])).split())
    if t.casefold() in seen: continue
    seen.add(t.casefold())
    h=int(hashlib.sha256(t.casefold().encode()).hexdigest(),16)
    out["dev" if h%2 else "test"].append({"t":t,"d":r["domain"]})
for k,v in out.items(): json.dump(v,open(k+".json","w"),ensure_ascii=False); print(k,len(v))
