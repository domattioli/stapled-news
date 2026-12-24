import json,math,collections
from scipy.stats import beta
Y=[4,10,17,18,25,26,27,32,34,37,39,40,41,51,52,57,58,61,65,66,68,72,74,78,81,85,88,89,91,97,98,99,101,105,106,109,110,114,115,116,117,118,120,121,125,126,127,132,133,140,144,145,148,149,152,156,158,164,165,169,171,175,177,178,181,186,188,190,193]
B=[6,11,14,28,30,31,44,46,47,48,54,60,62,63,64,67,69,71,76,77,79,96,102,103,108,112,122,134,139,143,153,160,174,176,179,182,191,194,196,197,198]
assert not set(Y)&set(B)
s=json.load(open("sample.json"))
for i,x in enumerate(s,1): x["l"]="Y" if i in Y else "B" if i in B else "N"
json.dump(s,open("labelled.json","w"))
cp=lambda k,n:(k/n,beta.ppf(.025,k,n-k+1) if k else 0,beta.ppf(.975,k+1,n-k) if k<n else 1)
c=collections.Counter((x["flag"],x["l"]) for x in s); print(c)
for f in (True,False):
    for name,ls in (("strict","Y"),("lenient","YB")):
        k=sum(c[f,l] for l in ls); print("flagged" if f else "unflagged",name,k,"of 100",[round(v,3) for v in cp(k,100)])
for i,x in enumerate(s,1):
    if x["flag"] and x["l"]=="N": print("FP",i,x["t"][:110],x["reasons"])
    if not x["flag"] and x["l"]!="N": print("MISS",x["l"],i,x["t"][:110],x["reasons"])
