import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
import pickle,sys; sys.path.insert(0,'src')
from collections import defaultdict,deque
d=pickle.load(open(sys.argv[1],'rb'))
B=[f for f in sorted(d['fills'],key=lambda x:x[0]) if f[1] in('v6-mom-top10','v7-multifactor-top10')]
print('first/last fill per strat',{s:(min(f[0] for f in B if f[1]==s),max(f[0] for f in B if f[1]==s),len([1 for f in B if f[1]==s])) for s in ('v6-mom-top10','v7-multifactor-top10')})
lots=defaultdict(deque); real=defaultdict(float)
for t,st,s,side,p in B:
    q=float(p['filled_quantity']); px=float(p['filled_avg_price'])
    if side=='BUY': lots[s].append([q,px,st,t]); continue
    while q>1e-9 and lots[s]:
        l=lots[s][0]; m=min(q,l[0]); real[(l[2],st)]+=m*(px-l[1]); l[0]-=m; q-=m
        if l[0]<1e-9: lots[s].popleft()
    if q>1e-9: real[('NO LOT',st)]+=q*px
print('realized by (opener, closer)',{k:round(v) for k,v in real.items()})
op=defaultdict(float)
last={}
for x in d['dec']: last[x['sym']]=x['px']
for s,L in lots.items():
    for l in L: op[l[2]]+=l[0]*(last[s]-l[1])
print('unrealized by opener',{k:round(v) for k,v in op.items()})
