import re,os,sqlite3,collections
from stapled.extract.claims import _has_negation,_extract_time_ref,_extract_location,_extract_action
from stapled.extract.framing import _extract_hedging_certainty
c=sqlite3.connect(os.environ["S"]+"/c/loaded.db")
T=[t for (t,) in c.execute("select title from article")]
print(len(T))
for n,f in (("time",_extract_time_ref),("loc",lambda t:_extract_location(t,""))):
    print(n,collections.Counter(f(t) for t in T).most_common(30))
print("neg",sum(map(_has_negation,T)))
print("strong",collections.Counter(_extract_hedging_certainty("",t)[0] for t in T))
may=[t for t in T if re.search(r"\bMay\b",t)]
print(len(may)); import random; random.seed(1); print("\n".join(random.sample(may,45)))
