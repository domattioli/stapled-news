"""Damaged file, 5% bad rows spread evenly: what do repeated runs report?"""
import sys,re; src=open(sys.argv[2]).read()
src=src.replace("for i in (100,2000,4000,6000,9995): rows[i]+=',extra'","for i in range(0,10000,20): rows[i]+=',extra'").replace("cut=[data.index(b'u9990,')+3]","cut=[]")
exec(compile(src,"x","exec"))
