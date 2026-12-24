const {detect}=require('/home/user/stapled-news/.claude/worktrees/agent-a79fdaf2ffb23b621/extension/detector.js');
const d=require('./dev.json'); const [,,mode,seed,n]=process.argv;
let s=+seed||1; const rnd=()=>{s=(s*1103515245+12345)%2147483648;return s/2147483648};
const r=d.map(x=>({...x,...detect(x.t)}));
console.log('flag rate',(r.filter(x=>x.flag).length/r.length).toFixed(4));
if(mode==='rules'){const c={};for(const x of r)for(const k of x.reasons){c[k]=c[k]||{all:0,alone:0,flag:0};c[k].all++;if(x.flag)c[k].flag++;if(x.reasons.length===1&&x.flag)c[k].alone++}console.table(c)}
else{let p=r.filter(x=>mode==='f'?x.flag:mode==='u'?!x.flag:x.reasons.some(y=>y.includes(mode))&&x.reasons.length===1);for(let i=0;i<n&&p.length;i++){const x=p.splice(Math.floor(rnd()*p.length),1)[0];console.log(x.d.slice(0,14)+' | '+x.t.slice(0,150)+' | '+x.reasons.map(y=>y.split(': ')[1]).join(','))}}
