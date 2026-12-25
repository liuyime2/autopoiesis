import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Do strategies the system creates later make better decisions? Gross 24h directional return of BUY/SELL signals by strategy birth order, against SPY."""
import pickle,numpy as np,bisect; from collections import defaultdict; S=LAB
d=pickle.load(open(S+'/live.pkl','rb')); D=sorted(d['dec'],key=lambda x:x['ts']); print('keys',list(D[0]),'| fills',len(d['fills']))
sid=next((k for k in('strat','strategy','sid','st') if k in D[0]),None); print('strategy key',sid)
F=[f for f in d['fills'] if f[1] and f[1] not in('v6-mom-top10','v7-multifactor-top10')]; first={}
for t,st,*_ in sorted(F,key=lambda f:f[0]): first.setdefault(st,t)
print('non-basket strategies that ever filled',len(first)); m=defaultdict(int)
for t in first.values(): m[t.strftime('%Y-%m')]+=1
print('first fill by month',dict(m))
