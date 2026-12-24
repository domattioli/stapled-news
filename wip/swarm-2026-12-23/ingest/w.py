import numpy as np, itertools, random, json, collections
from scipy.stats import rankdata
from stapled.analyze.consensus_distance import consensus_weights as cw, syndication_votes, build_event_vectors,_unit,PANEL_LEAN
L=["cnn.com","nytimes.com","npr.org","vox.com"]; R=["foxnews.com","breitbart.com"]; C=["apnews.com"]; U=["x.com","y.org"]
def show(n,o,t): w=cw(o,t); print(n,[round(float(x),3) for x in w],"sum",round(float(w.sum()),3))
show("3 wire+1 own left vs 1 right (want 1/6x3... ; .5):",L+R[:1],["w","w","w","own","r"])
show("unrated only, 2 distinct:",U,["a","b"]); show("no center/unrated:",[L[0],R[0]],["a","b"])
show("one outlet twice (2 headlines) + other left, right:",[L[0],L[0],L[1],R[0]],["a","b","c","d"])
show("wire across camps: 4L wire, R wire + R own:",L+R,["w"]*5+["own"])
print("zero votes camp",cw([L[0],R[0]],["a","b"],np.array([0.,1.])),cw([L[0]],["a"],np.array([0.])))
rng=random.Random(0); bad=0
for _ in range(3000):
    n=rng.randint(1,25); o=[rng.choice(L+R+C+U) for _ in range(n)]; t=[rng.choice("abcdefg") for _ in range(n)]
    w=cw(o,t); tot=collections.defaultdict(float)
    for a,b in zip(o,w): tot[PANEL_LEAN.get(a,"unrated")]+=b
    bad+=not np.allclose(list(tot.values()),1/len(tot))
print("property camp totals unequal:",bad,"of 3000")
# split-half null: exact P(rho>=.6) for n<=9
for n in range(2,10):
    base=np.arange(n); k=tot=0; lim=(1-0.6)*n*(n*n-1)/6
    if n<=9:
        P=np.array(list(itertools.permutations(range(n))),dtype=np.int16) if n<9 else None
        if n==9:
            q=np.array(list(itertools.permutations(range(9))),dtype=np.int8); d=((q-np.arange(9,dtype=np.int8)).astype(np.int16)**2).sum(1)
        else: d=((P-base)**2).sum(1)
        print("n",n,"P(rho>=0.6)=",round(float((d<=lim+1e-9).mean()),4))
