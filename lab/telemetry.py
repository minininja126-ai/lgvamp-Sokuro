"""Compact per-tick compressed records; summaries written atomically."""
import gzip,json,os,shutil
from pathlib import Path
def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,indent=2,sort_keys=True,allow_nan=False)+'\n',encoding='utf-8')
    os.replace(tmp,path)
class Trace:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.file=gzip.open(self.path,'wt',encoding='utf-8',compresslevel=3)
    def write(self,row):
        self.file.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')
    def close(self):self.file.close()
    def __enter__(self):return self
    def __exit__(self,*a):self.close()
def disk_ok(path,min_free_mb=1024):
    return shutil.disk_usage(path).free>=min_free_mb*1024*1024
