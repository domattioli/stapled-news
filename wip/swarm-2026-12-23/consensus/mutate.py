import json,os,re,shutil,subprocess,sys
W='/home/user/stapled-news/.claude/worktrees/agent-a829bd29f6a105fb9'; D='/tmp/claude-0/s/719612208334/scratchpad/D'
html=open(W+'/docs/consensus.html').read(); raw=open(W+'/docs/data/consensus_us.json').read()
def run(test,h,b):
    t=D+'/mut'; shutil.rmtree(t,ignore_errors=True); os.makedirs(t+'/docs/data')
    open(t+'/docs/consensus.html','w').write(h)
    if b is not None: open(t+'/docs/data/consensus_us.json','w').write(b)
    p=subprocess.run(['node',test],cwd=t,capture_output=True,text=True)
    lines=[l for l in (p.stdout+p.stderr).splitlines() if l.startswith('  - ')]
    return p.returncode,(lines[0][:110] if lines else '')
def sub(a,b,s=html):
    assert a in s,a; return s.replace(a,b,1)
def bj(f):
    d=json.loads(raw); f(d); return json.dumps(d)
def pop(*k):
    def f(d):
        for x in k[:-1]: d=d[x]
        d.pop(k[-1])
    return f
M=[]
tries=[m.end() for m in re.finditer(r'\n                try \{|\n            try \{',html)]
for n,i in enumerate(tries): M.append((f'throw in try block {n+1}/{len(tries)}',html[:i]+'\nthrow new Error("mutant");'+html[i:],raw))
M+=[('syntax error',sub('function plainText(s) {','function plainText(s) {{('),raw),
('handler throws at its start',sub('.then(usData => {','.then(usData => { throw new Error("mutant");') if '.then(usData => {' in html else html.replace('.then(data => {','.then(data => { throw new Error("mutant");',1),raw),('wrong bundle address',sub("fetch('data/consensus_us.json","fetch('data/consensus.json"),raw),('charts not drawn',html.replace('Plotly.newPlot(','void ('),raw),('week order lost',sub(", categoryorder: 'category ascending'",''),raw),('bundle file missing',html,None),('bundle truncated',html,raw[:len(raw)//2]),
('bundle NaN',html,re.sub(r'"rho": [\d.]+','"rho": NaN',raw)),
('heading hard-coded: both pass',re.sub(r'id="validation-title">[^<]*','>Both Validation Gates Pass',html),raw),
('kicker counts shown rows',sub('${event.n_outlets} OUTLETS','${shownCount} OUTLETS'),raw),
('alignment 0 shown neutral',sub('token.alignment ?? 0.5','token.alignment || 0.5'),raw),
('gate flag contradicts rho',html,bj(lambda d:d['validation']['v2_split_half'].update(gate_pass=True))),
('section removed',re.sub(r'<div[^>]*id="sec-regional"[\s\S]*?(?=<div[^>]*id="sec-validation")','',html) if re.search(r'<div[^>]*id="sec-regional"',html) else re.sub(r'<section[^>]*id="sec-regional"[\s\S]*?</section>','',html),raw),
('headline via innerHTML',sub('consensusLine.textContent = plainText(event.consensus_headline)','consensusLine.innerHTML = event.consensus_headline'),raw)]
for k in ['validation','consensus_lean','lean_breakdown','ranking','events_detail','regional_impact','syndication','panel_spectrum','weekly_display','corpus']:
    M.append((f'bundle without {k}',html,bj(pop(k))))
assert all(h!=html or b!=raw for _,h,b in M),[n for n,h,b in M if h==html and b==raw]
old=new=0
for n,h,b in M:
    o,_=run(D+'/old_test.js',h,b); w,l=run(W+'/test_consensus.js',h,b); old+=o!=0; new+=w!=0
    print(f'{n:36s} old={"RED" if o else "green":5s} new={"RED" if w else "green":5s} {l}')
print(f'mutants {len(M)}: old red {old}, new red {new}')
import sys
if len(sys.argv)>1: sys.exit()
ids=re.findall(r'id="([^"]+)"',html[:html.rindex('<script>')]); o=w=0; miss=[]
for i in ids:
    h=html.replace(f'id="{i}"','',1); a=run(D+'/old_test.js',h,raw)[0]; c=run(W+'/test_consensus.js',h,raw)[0]
    o+=a!=0; w+=c!=0
    if not c: miss.append(i)
print(f'id removed, {len(ids)} ids: old red {o}, new red {w}, new missed {miss}')
print('unmutated',run(D+'/old_test.js',html,raw)[0],run(W+'/test_consensus.js',html,raw)[0])
