from emx import *
import warnings; warnings.filterwarnings('ignore')
out={'heur':[], 'exact':[]}; st=[]
for cert in (None,(.5,1),(.05,1)):
    for ex in (False,True):
        v=0;mx=0;mae=[]
        for s in range(40):
            cbe,tr,se,sp=data(s,cert=cert); J=len(se); F=flat(cbe,J)
            r=fit(F,J,np.full(J,.7),np.full(J,.7),exact=ex); d=np.diff(r['tr']); v+=(d<-1e-8).any(); mx=min(mx,d.min()); mae.append(np.abs(np.r_[r['sens']-se,r['spec']-sp]).mean())
        print(cert,'exactM' if ex else 'certM ','runs with LL decrease',v,'/40 worst',mx,'MAE',round(np.mean(mae),3))
print('dev em: status and trace drops')
from collections import Counter
for cert in (None,(.5,1),(.05,1)):
    c=Counter(); drops=0; its=[]; same=0; close=0
    for s in range(25):
        cbe,tr,se,sp=data(s,cert=cert); J=len(se); ol=list(range(J)); ix={i:i for i in ol}
        rs=[em_dev._run_em_single(cbe,ol,ix,RunConfig(),42+k) for k in range(2)]
        r=rs[0]; c[r['status']]+=1; d=np.diff(r['ll_trace']); drops+=(d<-1e-8).any(); its.append(r['iterations'])
        same+=np.array_equal(rs[0]['sens'],rs[1]['sens']) and rs[0]['log_likelihood']==rs[1]['log_likelihood']
        # params stationary?
        F=flat(cbe,J); 
    print(cert,dict(c),'runs with reported-LL drop',drops,'/25 median iters',np.median(its),'restart0==restart1',same)
