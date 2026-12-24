import socket,subprocess,threading,os,sys
s=socket.socket(); s.bind(("127.0.0.1",0)); s.listen(50); seen=[]
def run():
    while True:
        c,_=s.accept(); c.settimeout(2)
        try: seen.append(c.recv(200).split(b"\r\n")[0])
        except Exception as e: seen.append(repr(e))
        c.close()
threading.Thread(target=run,daemon=True).start()
u=f"http://127.0.0.1:{s.getsockname()[1]}"
env=dict(os.environ); env.update({k:u for k in ("HTTPS_PROXY","https_proxy","HTTP_PROXY","http_proxy","ALL_PROXY","all_proxy")})
r=subprocess.run("node --test extension/test/*.test.js",shell=True,env=env,capture_output=True,text=True)
print(r.returncode,[l for l in r.stdout.splitlines() if l.startswith(("# pass","# fail","# skip"))],"proxy hits",seen)
