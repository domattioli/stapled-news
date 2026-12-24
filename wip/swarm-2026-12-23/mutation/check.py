import sys; T="/tmp/claude-0/s/719612208334/scratchpad/F/mut/tree"; sys.argv=["x",T,"/dev/null"]
sys.path.insert(0,"/tmp/claude-0/s/719612208334/scratchpad/F/mut")
import mutate as m
for i,(o,f,old,new,nth,d) in enumerate(m.M):
    s=(m.ROOT/"src/stapled"/f).read_text()
    c=s.count(old)
    if c!=1: print(i,f,d,"count",c,"nth",nth)
print(len(m.M)); 
for f in sorted({x[1] for x in m.M}): print(f,[t.split('/')[-1] for t in m.tests_for(f)])
