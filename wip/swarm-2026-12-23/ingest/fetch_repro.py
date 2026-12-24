import gzip,importlib.util,os,sys,tempfile,csv,io
path,case=sys.argv[1],sys.argv[2]
d=tempfile.mkdtemp(); os.environ["OUT_DIR"]=d; os.environ["FETCH_MODE"]="rss"; os.environ.pop("CORPUS_STORE",None)
sp=importlib.util.spec_from_file_location("f",path); m=importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
m.time.sleep=lambda s:None
m._get=lambda url,timeout=30: b"<rss><item><title>New</title><link>http://n/1</link></item></rss>" if "politico" in url else b"[]"
out=os.path.join(d,"headlines.csv.gz")
buf=io.StringIO(); w=csv.writer(buf); w.writerow(["domain","title","url","seendate","source"])
for i in range(5000): w.writerow(["a.com",f"T{i} {os.urandom(8).hex()}",f"http://a/{i}","20260101T000000Z","rss"])
data=gzip.compress(buf.getvalue().encode())
if case=="truncated": data=data[:len(data)//2]
if case=="empty": data=b""
if case=="garbage": data=b"<<<<<<< HEAD"
if case=="dupes": data=gzip.compress(buf.getvalue().encode()+b"a.com,again,http://a/1,20260101T000000Z,rss\n"*5)
open(out,"wb").write(data)
rc=0
try: m.main()
except SystemExit as e: rc=e.code
same=open(out,"rb").read()==data
try: n=len(list(csv.DictReader(gzip.open(out,"rt"))))
except Exception as e: n=type(e).__name__
print(f"{case}: exit={rc} file_untouched={same} rows_now={n}")
