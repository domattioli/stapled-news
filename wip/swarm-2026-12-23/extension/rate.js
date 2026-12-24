const {detect}=require('/home/user/stapled-news/.claude/worktrees/agent-a79fdaf2ffb23b621/extension/detector.js');
const a=[...require('./dev.json'),...require('./test.json')];const by={};let f=0;for(const x of a){const g=detect(x.t).flag;f+=g;(by[x.d]=by[x.d]||[0,0])[0]+=g;by[x.d][1]++}
console.log('all',f,a.length,(f/a.length).toFixed(4)); const t=require('./test.json');let g=0;for(const x of t)g+=detect(x.t).flag;console.log('test',g,t.length,(g/t.length).toFixed(4));
console.log(Object.entries(by).filter(x=>x[1][1]>=500).sort((p,q)=>q[1][0]/q[1][1]-p[1][0]/p[1][1]).map(([d,[k,n]])=>`${d} ${k}/${n} ${(100*k/n).toFixed(1)}%`).join('\n'))
