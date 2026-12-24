"""stage.py file blob-file: stage given content for file without touching the working tree"""
import subprocess,sys
h=subprocess.check_output(['git','hash-object','-w',sys.argv[2]],text=True).strip()
subprocess.check_call(['git','update-index','--cacheinfo','100644,%s,%s'%(h,sys.argv[1])])
