import gzip,csv,re,os
S=os.environ["S"]
T=[r["title"] for r in csv.DictReader(gzip.open(S+"/corpus/headlines-2026-11-18.csv.gz","rt",encoding="utf-8",errors="replace")) if r["title"]]
print(len(T))
def c(p,f=0,show=0):
    m=[t for t in T if re.search(p,t,f)]
    print(f"{len(m):6d}  {p}  {['','I'][bool(f)]}")
    for t in m[:show]: print("        ",t)
    return m
from stapled.align.cluster import ALIAS_MAP
sub=sum("us" in t.lower() for t in T); bound=sum(bool(re.search(r"(?<!\w)us(?!\w)",t.lower())) for t in T)
print("titles containing substring us",sub,"bounded us",bound)
c(r"\bUS\b"); c(r"\bus\b",0,3); c(r"\bUs\b",0,3)
c(r"\bjustice department\b",re.I); c("u\\.s\\.",re.I)
print("--negation")
c(r"\bdenied\b",re.I); c(r"\bden(y|ies|ying)\b",re.I,2); c(r"\brefused\b",re.I); c(r"\brefus(e|es|ing)\b",re.I); c(r"\bfailed\s+to\b",re.I); c(r"\bfail(s|ing)?\s+to\b",re.I)
c(r"n['’]t\b",re.I,3); c(r"n’t\b",re.I); c(r"\bcannot\b",re.I); c(r"\bno\s+",re.I); c(r"\bno kings\b",re.I,2); c(r"\bNo\.\s*\d",0,2); c(r"\bno (longer)\b",re.I); c(r"\bnot only\b",re.I); c(r"\bnever\b",re.I); c(r"\bwithout\b",re.I)
print("--may"); c(r"\bmay\b",re.I); c(r"\bMay\s+\d{1,2}\b",0,3); c(r"\b(in|on|this|last|since|until|by|late|early|mid|through|before|after|of)[ -]May\b",0,5); c(r"\bmay\b")
print("--abbr"); c(r"\b(U\.S|Sen|Gov|Rep|Dr|Mr|Mrs|Ms|vs|St|Jr|Gen|Lt|D\.C|No)\.\s",0,3); c(r"[.!?]\s+\S")
print("--months"); 
for m in ["Mar","May","Jan","Dec","Sep","Jun","Apr","Oct","Nov","Jul","Feb","Aug"]:
    a=sum(m in t for t in T); b=sum(bool(re.search(r"\b"+m+r"\b",t)) for t in T); print(m,a,b)
