import subprocess
W='/home/user/stapled-news/.claude/worktrees/agent-a829bd29f6a105fb9/'
C='src/stapled/analyze/consensus_distance.py'
T={C:'tests/unit/test_consensus_distance.py','src/stapled/export/explore.py':'tests/unit/test_explore_export.py','src/stapled/export/site.py':'tests/unit/test_site_export.py'}
s=open(W+C).read()
M=[(C,'syndication votes all 1','    return np.array([1.0 /',None),
(C,'event_outlets dropped in ranking','(row["distance"], float(row.get("event_outlets", 1)))','(row["distance"], 1.0)'),
(C,'event_outlets dropped in camps','groups[lean].append((r["distance"], float(r.get("event_outlets", 1))))','groups[lean].append((r["distance"], 1.0))'),
(C,'split-half minimum 10 to 1','len(h1_dists) >= 10 and len(h2_dists) >= 10','len(h1_dists) >= 1 and len(h2_dists) >= 1'),
(C,'split-half minimum in one half only','len(h1_dists) >= 10 and len(h2_dists) >= 10','len(h1_dists) >= 10 or len(h2_dists) >= 10'),
(C,'split-half gate always passes','gate_pass = rho >= 0.6 and n_outlets >= SPLIT_HALF_MIN_OUTLETS','gate_pass = True'),
(C,'split-half ignores rho','gate_pass = rho >= 0.6 and n_outlets','gate_pass = n_outlets'),
(C,'split-half ignores outlet count','rho >= 0.6 and n_outlets >= SPLIT_HALF_MIN_OUTLETS\n\n','rho >= 0.6\n\n'),
(C,'lean axis sign','        axis = R - L\n','        axis = L - R\n'),
(C,'mean ordinal sign','sum(LEAN_ORDINAL[c] * weight_by[c]','sum(-LEAN_ORDINAL[c] * weight_by[c]'),
(C,'unrated majority > 0','> len(outs) / 2','> 0'),(C,'unrated majority >=','> len(outs) / 2','>= len(outs) / 2'),
('src/stapled/export/explore.py','no + clusters','total - clustered + clusters','total - clustered'),
('src/stapled/export/site.py','outlet order','ORDER BY ror.est_reliability DESC','ORDER BY ror.est_reliability ASC'),
('src/stapled/export/site.py','int truncation','round(confidence * 100)','int(confidence * 100)')]
import re
M=[M[0],M[6]]
for f,n,a,b in M:
    s=open(W+f).read()
    if b is None:
        i=s.index('def syndication_votes'); j=s.index('\ndef ',i+5); body=s[i:j]; k=body.rindex('    return '); m=s[:i]+body[:k]+'    return np.ones(len(titles))\n\n'+s[j:]
    else:
        assert s.count(a)==1,(n,s.count(a)); m=s.replace(a,b)
    open(W+f,'w').write(m)
    try: p=subprocess.run(['python','-m','pytest','-q','-p','no:cacheprovider',T[f]],cwd=W,capture_output=True,text=True)
    finally: open(W+f,'w').write(s)
    fl=[l.split('::')[1].split(' ')[0] for l in p.stdout.splitlines() if l.startswith('FAILED')]
    print(f'{n:36s}','KILLED' if p.returncode==1 else 'SURVIVED rc%d'%p.returncode,len(fl),fl[:2],flush=True)
