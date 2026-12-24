"""A mostly good file: 10,000 rows, 5 bad (0.05%). The connection drops near the end; the rest holds one bad row."""
import http.server,threading,tempfile,sys
from stapled.db import connect
from stapled.ingest.stream import iter_remote_lines
rows=[f'u{i},title {i}' for i in range(10000)]
for i in (100,2000,4000,6000,9995): rows[i]+=',extra'
data=('url,title\n'+'\n'.join(rows)+'\n').encode(); cut=[data.index(b'u9990,')+3]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        r=self.headers.get('Range'); a,b=0,len(data)
        if r:
            x,y=r[6:].split('-'); a=int(x); b=min(len(data),int(y)+1) if y else len(data)
            if a>=len(data): self.send_response(416); self.send_header('Content-Range',f'bytes */{len(data)}'); self.send_header('Content-Length','0'); self.end_headers(); return
            self.send_response(206); self.send_header('Content-Range',f'bytes {a}-{b-1}/{len(data)}')
        else: self.send_response(200)
        self.send_header('ETag','"v1"'); self.send_header('Content-Length',str(b-a)); self.end_headers()
        body=data[a:b]
        if cut and b==len(data) and a<cut[0]: body=data[a:cut.pop()]
        self.wfile.write(body); self.close_connection=True
s=http.server.ThreadingHTTPServer(('127.0.0.1',0),H); threading.Thread(target=s.serve_forever,daemon=True).start()
c=connect(tempfile.mkdtemp(dir=sys.argv[1])+'/x.db'); u=f'http://127.0.0.1:{s.server_port}/f.csv'; got=set()
for k in range(4):
    try:
        for b in iter_remote_lines(u,20000,c): got|={x['url'] for x in b}
        e='ok'
    except Exception as x: e=f'{type(x).__name__}: {x}'
    print('run',k+1,e[:130],'| rows',len(got),'of 9995 | cursor',tuple(c.execute('select byte_offset,done from source_cursor').fetchone()),'of',len(data))
