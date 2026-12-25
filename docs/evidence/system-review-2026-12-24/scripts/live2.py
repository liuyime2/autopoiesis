import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
import pickle,sys,numpy as np; sys.path.insert(0,'src')
from collections import defaultdict,deque,Counter
d=pickle.load(open(sys.argv[1],'rb')); fl=sorted(d['fills'],key=lambda x:x[0]); last={}
for x in d['dec']: last[x['sym']]=x['px']
lots=defaultdict(deque); real=defaultdict(float); un=defaultdict(float); nolot=Counter(); vol=Counter(); n=Counter()
def fam(s): return 'v6' if s.startswith('v6') else 'v7' if s.startswith('v7') else 'sleeve' if s=='core-sleeve' else 'model/rule strategies'
for t,st,s,side,p in fl:
    if not p.get('filled_avg_price') or not p.get('filled_quantity'): print('fill without price',t,st,s,side,{k:p.get(k) for k in ('filled_quantity','filled_avg_price','price','quantity')}); continue
    q=float(p['filled_quantity']); px=float(p['filled_avg_price']); vol[fam(st)]+=q*px; n[fam(st)]+=1
    if side=='BUY': lots[s].append([q,px,fam(st)]); continue
    while q>1e-9 and lots[s]:
        l=lots[s][0]; m=min(q,l[0]); real[l[2]]+=m*(px-l[1]); l[0]-=m; q-=m
        if l[0]<1e-9: lots[s].popleft()
    if q>1e-9: nolot[s,fam(st)]+=q
for s,L in lots.items():
    for l in L: un[l[2]]+=l[0]*(last.get(s,l[1])-l[1])
for k in n: print(k.ljust(22),'fills',n[k],'traded $%.0f'%vol[k],'realized %+.0f unrealized %+.0f'%(real[k],un[k]))
print('sold without a lot',dict(nolot))
m=d['marks']; e=np.array([x.equity for x in m]); sp=np.array([x.spy for x in m]); i=next(k for k,x in enumerate(m) if x.day.isoformat()>='2026-11-24')
for a,b,nme in ((0,i+1,'before basket'),(i,len(m),'since basket')):
    re=np.diff(e[a:b])/e[a:b-1]; rs=np.diff(sp[a:b])/sp[a:b-1]; print(nme,m[a].day,m[b-1].day,'acct %+.2f%% spy %+.2f%%'%(100*(e[b-1]/e[a]-1),100*(sp[b-1]/sp[a]-1)),'beta %.2f'%(np.cov(re,rs)[0,1]/rs.var()),'n',len(re))
D=d['dec']; print('sources',Counter((x['src'],x['act']) for x in D).most_common(12)); print('execution',Counter(x['exe'] for x in D))
ll=[x for x in D if x['src']=='llm']; print('llm decisions',len(ll),'overrides',sum(1 for x in ll if x['rule'] and x['rule']!=x['act']))
bym=defaultdict(Counter)
for x in ll: bym[x['ts'].isoformat()[:7]]['override' if x['rule'] and x['rule']!=x['act'] else 'same' if x['rule'] else 'norule']+=1
print({k:dict(v) for k,v in bym.items()})
