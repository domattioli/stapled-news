const {detect}=require('/home/user/stapled-news/.claude/worktrees/agent-a79fdaf2ffb23b621/extension/detector.js');
let s=20261223;const rnd=()=>{s|=0;s=s+0x6D2B79F5|0;let t=Math.imul(s^s>>>15,1|s);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};
const d=require('./test.json').map(x=>({...x,...detect(x.t)}));
const take=(p,n)=>{p=p.slice();const o=[];while(o.length<n)o.push(p.splice(Math.floor(rnd()*p.length),1)[0]);return o};
const f=d.filter(x=>x.flag),u=d.filter(x=>!x.flag);
const mix=take([...take(f,100),...take(u,100)],200);
require('fs').writeFileSync('sample.json',JSON.stringify(mix));
mix.forEach((x,i)=>console.log(i+1,x.d.slice(0,16),'|',x.t.slice(0,220)));
