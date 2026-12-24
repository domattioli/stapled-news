import time,sys
from stapled.db import connect
from stapled.ingest.us_headlines import load_us_headlines
from stapled.extract.claims import extract_all_unextracted
from stapled.extract.framing import update_all_framing
c=connect(sys.argv[2]); t=time.time(); r=load_us_headlines(c,sys.argv[1]); print("load", round(time.time()-t,1), r, flush=True)
t=time.time(); r=extract_all_unextracted(c); print("extract", round(time.time()-t,1), r, flush=True)
t=time.time(); r=update_all_framing(c); print("framing", round(time.time()-t,1), r, flush=True)
