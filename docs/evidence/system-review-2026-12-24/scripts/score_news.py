import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Score headlines with the resident model. Same model, same context size as production, so nothing is reloaded."""
import json,sys,random,math,time,requests
from concurrent.futures import ThreadPoolExecutor
src,dst,N,W=sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]); URL=os.environ.get('READER_URL','http://127.0.0.1:11434'); MODEL=os.environ.get('READER','gemma4:e4b'); CTX=int(requests.get(URL+'/api/ps',timeout=10).json()['models'][0]['context_length'])
it=[json.loads(l) for l in open(src)]; random.Random(7).shuffle(it); it=it[:N]
try: done={json.loads(l)['k'] for l in open(dst)}
except FileNotFoundError: done=set()
def one(x):
    if x['k'] in done: return None
    text=("You are an equity analyst. How does this news affect the stock price of %s over the next trading day?\nA) positive: good news for the stock\nB) neutral: no clear effect, or not about the company itself\nC) negative: bad news for the stock\n\nHeadline: %s\nSummary: %s\n\nAnswer with exactly one letter: A, B or C."%(x['sym'],x['h'],x['s']))
    for _ in range(3):
        try:
            j=requests.post(URL+'/api/chat',json=dict(model=MODEL,messages=[dict(role='user',content=text)],stream=False,think=False,logprobs=True,top_logprobs=20,keep_alive=-1,options=dict(temperature=0,num_ctx=CTX,num_predict=1)),timeout=120).json(); m=dict(A=0.,B=0.,C=0.)
            for tk in j['logprobs'][0]['top_logprobs']:
                k=tk['token'].strip().strip('*()').upper()
                if k in m: m[k]+=math.exp(tk['logprob'])
            s=sum(m.values()); return dict(k=x['k'],p=m['A']/s,n=m['C']/s,mass=s) if s>.5 else dict(k=x['k'],p=None,n=None,mass=s)
        except Exception as e: err=repr(e)[:200]; time.sleep(2)
    return dict(k=x['k'],p=None,n=None,err=err)
t0=time.time()
with open(dst,'a') as f, ThreadPoolExecutor(W) as p:
    for i,r in enumerate(p.map(one,it)):
        if r: f.write(json.dumps(r)+'\n')
        if i%500==0: f.flush(); print(i,len(it),'%.0fs'%(time.time()-t0),r,flush=True)
print('finished')
