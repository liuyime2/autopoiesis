import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Members per month and overnight items from the forward cache, for the news study."""
import json,os,sys,numpy as np,datetime as dt; from concurrent.futures import ProcessPoolExecutor; from zoneinfo import ZoneInfo; import pickle
S=LAB; F=RT+'replay/universe-forward-1Day-adjall/'
def rd(f):
    d=json.load(open(F+f)); return f[:-5],[(b['t'][:10],b['o'],b['c'],b['v']) for b in d.get('bars',[]) if b['t'][:10]>='2025-09-01'] if isinstance(d,dict) else []
if __name__=='__main__':
    fs=[f for f in os.listdir(F) if f.endswith('.json') and 'manifest' not in f]
    with ProcessPoolExecutor(16) as p: B={s:b for s,b in p.map(rd,fs,chunksize=64) if len(b)>=126}
    cal=sorted({x[0] for b in B.values() for x in b}); cal=[c for c in cal if sum(1 for s in ('AAPL','MSFT','NVDA') if any(x[0]==c for x in B[s]))==3]
    firsts={}; 
    for c in cal: 
        if c>='2026-06-01': firsts.setdefault(c[:7],c)
    M={}
    for m,day in firsts.items():
        sc=[]
        for s,b in B.items():
            q=[x for x in b if x[0]<day]
            if len(q)<126 or (dt.date.fromisoformat(day)-dt.date.fromisoformat(q[-1][0])).days>7 or q[-1][2]<5: continue
            sc.append((float(np.median([x[2]*x[3] for x in q[-63:]])),s))
        sc.sort(key=lambda z:(-z[0],z[1])); M[m]=[s for _,s in sc[:500]]
    allm=sorted({s for v in M.values() for s in v}); pickle.dump(dict(M=M,cal=cal,B={s:B[s] for s in allm}),open(S+'/fw.pkl','wb')); print({k:len(v) for k,v in M.items()},len(allm),cal[-1])
