import sqlite3,os,numpy as np
import stapled.analyze.consensus_distance as m
c=sqlite3.connect(f"file:{os.environ['S']}/b/aligned.db?mode=ro",uri=True)
a=m.consensus_lean_axis(c)
def percamp(titles,outlets):
    k=[(m.PANEL_LEAN.get(o,"unrated"),m.normalize_headline(t)) for o,t in zip(outlets,titles)]
    n=m.Counter(k); return np.array([1/n[x] for x in k])
pos=[];aff=0;d=[]
for e in a["per_event"]:
    _,o,t=m._event_members(c,e["event_id"]); v=percamp(t,o); g=m.syndication_votes(t); aff+=not np.allclose(v,g)
    _,X=m.build_event_vectors(t); l=np.array([m.PANEL_LEAN.get(x)=="left" for x in o]); r=np.array([m.PANEL_LEAN.get(x)=="right" for x in o])
    L=m._unit(X.T.dot(v*l)); R=m._unit(X.T.dot(v*r)); C=m._unit(X.T.dot(m._lean_bucket_weights(o,v))); ax=R-L
    if ax@ax<1e-18: continue
    p=float((C-L)@ax/(ax@ax)); pos.append(p); d.append(abs(p-e["position"]))
print("scored",a["n_events_scored"],"mean",a["mean_position"],a["ci_low"],a["ci_high"]); print("events where a headline crosses camps",aff,"mean position per-camp dedup",round(np.mean(pos),4),"max shift",round(max(d),3))
