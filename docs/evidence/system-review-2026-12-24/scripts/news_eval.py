import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""The registered tests of news_spec.md, and nothing else."""
import json,pickle,numpy as np; from collections import defaultdict; S=LAB
d=pickle.load(open(S+'/fw.pkl','rb')); cal=[c for c in d['cal']]; ix={c:i for i,c in enumerate(cal)}; syms=sorted(d['B']); si={s:i for i,s in enumerate(syms)}; T,K=len(cal),len(syms); O=np.full((T,K),np.nan); C=O.copy()
for s,b in d['B'].items():
    for c,o,cl,v in b:
        if c in ix: O[ix[c],si[s]]=o; C[ix[c],si[s]]=cl
Q={(o['k']):o for o in map(json.loads,open(S+'/queue.jsonl'))}; sc=defaultdict(list); bad=0
for l in open(S+'/scores.jsonl'):
    r=json.loads(l)
    if r['p'] is None: bad+=1; continue
    o=Q[r['k']]; sc[o['sym'],o['d']].append(r['p']-r['n'])
sc={k:np.mean(v) for k,v in sc.items()}; anyn=pickle.load(open(S+'/anynews.pkl','rb')); mem={m:np.array([s in set(v) for s in syms]) for m,v in d['M'].items()}
R=np.full((T,K),np.nan); R[1:]=C[1:]/C[:-1]-1; rk=lambda v:v.argsort().argsort()/max(1,len(v)-1)-.5
A=[]; days=[c for c in cal if '2026-06-02'<=c<='2026-12-11' and ix[c]+4<T]
for c in days:
    t=ix[c]; m=mem[c[:7]]&~np.isnan(O[t])&~np.isnan(C[t+4])&~np.isnan(C[t-1]); mr=np.array([np.nanmean(R[u][mem[c[:7]]]) for u in range(t-21,t)]); X=R[t-21:t]-mr[:,None]; rev=-(X[-1])/np.nanstd(X,0); m&=~np.isnan(rev)
    h=C[t+4]/O[t]-1; h=h-h[m].mean(); g=O[t]/C[t-1]-1; g=g-g[m].mean(); h1=C[t]/O[t]-1; h1=h1-h1[m].mean()
    for j in np.flatnonzero(m): A.append((t,sc.get((syms[j],c),np.nan),(syms[j],c) in anyn,rev[j],h[j],g[j],h1[j]))
A=np.array(A,float); D=A[:,0]; ud=np.unique(D); print('name-days',len(A),'scored',int((~np.isnan(A[:,1])).sum()),'days',len(ud),'unreadable items',bad)
def byday(f,sub):
    v=[]
    for u in ud:
        a=sub[sub[:,0]==u]; v.append(f(a) if len(a)>=10 else np.nan)
    return np.array(v)
ic=lambda i,k:(lambda a:np.corrcoef(rk(a[:,i]),rk(a[:,k]))[0,1])
def boot(v,n=4000,b=5):
    v=v[~np.isnan(v)]; L=len(v); g=np.random.default_rng(20261224); q=(g.integers(0,L,(n,L//b+1))[:,:,None]+np.arange(b))%L; m=v[q.reshape(n,-1)[:,:L]].mean(1); return v.mean(),np.quantile(m,.025),np.quantile(m,.975),2*min((m<=0).mean(),(m>=0).mean()),L
S1=A[~np.isnan(A[:,1])]; p=lambda n,r:print(n.ljust(58),'%+.4f [%+.4f,%+.4f] p=%.3f days=%d'%r)
p('check: score vs overnight reaction (not tradable)',boot(byday(ic(1,5),S1))); p('H1: score vs open->close(t+4)',boot(byday(ic(1,4),S1)))
no,ye=A[A[:,2]==0],A[A[:,2]==1]; a,b=byday(ic(3,4),no),byday(ic(3,4),ye); p('   reversal IC, no news',boot(a)); p('   reversal IC, news',boot(b)); p('H2: difference',boot(a-b))
def slope(a): Z=np.c_[np.ones(len(a)),a[:,1],rk(a[:,3])]; return np.linalg.lstsq(Z,a[:,4],rcond=None)[0][1]*1e4
p('H3: slope on score, bps over 5 days, reversal controlled',boot(byday(slope,S1))); p('described only: score vs same-day open->close',boot(byday(ic(1,6),S1)))
