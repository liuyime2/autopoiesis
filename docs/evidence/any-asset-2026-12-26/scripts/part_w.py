"""addendum2.md. REAL prices to 2025-10-31. Tuning is walk-forward, one choice each January."""
import io,contextlib,itertools
with contextlib.redirect_stdout(io.StringIO()): from part_a import *
sp=C.SPY.pct_change(fill_method=None)
def rule(P,r,look,skip,k,filt,iv,mix=None):
    V=P.values; Rr=P.pct_change(fill_method=None).values; c=np.cumsum(~np.isnan(V),0); cr=np.cumsum(np.log1p(r.values)); N=V.shape[1]
    def w_(i):
        e=c[i]>=253; m=np.where(e,V[i-skip]/V[i-look]-1,-9.); h=np.argsort(-m,kind='stable')[:k]; h=h[e[h]]; w=np.zeros(N)
        if iv: s=1/np.maximum(Rr[i-62:i+1][:,h].std(0),1e-5); w[h]=s/s.sum()
        else: w[h]=1/len(h)
        if filt: w=np.where(m>np.expm1(cr[i-skip]-cr[i-look]),w,0.)
        return w
    return w_
def book(P,r,grid,start,mix=False):
    o={}
    for g in grid:
        f=rule(P[SAFE] if mix else P,r,*g); o[g]=sim(P,r,(lambda i,f=f:np.concatenate([[.4],.6*f(i)])) if mix else f,start)[0]
    return pd.DataFrame(o)
def tval(x,m):
    b=np.cov(x,m)[0,1]/m.var(ddof=1); a=x-b*m; return a.mean()/a.std()*len(a)**.5
def walk(n,B,mk,r,first,split,comp):
    e=B.sub(r.reindex(B.index),axis=0); m=(mk-r).reindex(B.index); out=[]; ch=[]
    for y in range(first,2026):
        past=B.index.year<y; t=[tval(e.values[past,j],m.values[past]) for j in range(B.shape[1])]; j=int(np.argmax(t)); ch.append((y,B.columns[j])); out.append(B.iloc[B.index.year==y,j])
    x=pd.concat(out); v=line(n+' tuned each year',x,mk,r,split=split); ix=x.index; full=[(e.reindex(ix)[c].mean()-np.cov(e[c].reindex(ix),m.reindex(ix))[0,1]/m.reindex(ix).var()*m.reindex(ix).mean())*25200 for c in B.columns]
    print('   same days: best setting with hindsight %+.2f%%, median setting %+.2f%%, share of settings above zero %.0f%%'%(max(full),np.median(full),100*np.mean(np.array(full)>0)),'| settings used:',len({c for _,c in ch}),'last',ch[-1]); 
    line('   '+comp[0],comp[1].reindex(ix),mk,r,split=split); return v,x
V={}
G1=list(itertools.product((63,126,189,252),(0,21),(2,4,6),(0,1),(0,1))); V['W1 funds']=walk('W1 funds',book(P,rf,G1,S0),sp,rf,2010,'2017-12-31',('SPY',sp))
G2=[g+(0,) for g in itertools.product((63,126,189,252),(0,21),(3,5,10,15,20),(0,1))]; V['W2 industries']=walk('W2 industries',book(IP,irf,G2,'1963-07-01').loc[:],ff.mkt,ff.rf,1975,'2009-12-31',('all 49 equal',I.mean(axis=1)))
G3=list(itertools.product((63,126,189,252),(0,21),(2,3,6),(0,1),(0,1))); V['W3 account']=walk('W3 account',book(PX,rf,G3,S0,mix=True),sp,rf,2010,'2017-12-31',('40% SPY, 60% bills',base[0]))
ks=sorted(V,key=lambda k:V[k][0][1]); adj=0
for j,k in enumerate(ks): a,p,h=V[k][0]; adj=max(adj,min(1,p*(3-j))); print('VERDICT',k,'Holm p %.4f'%adj,'SHOWN' if adj<.05 and a>0 and min(h)>0 else 'NOT SHOWN')
x=V['W3 account'][1]; d=x-base[0].reindex(x.index); print('W3 minus 40/60 bills %+.2f%%/yr t %.2f'%(d.mean()*25200,d.mean()/d.std()*len(d)**.5)); f=E['E4 ACCOUNT'][0].reindex(x.index)-base[0].reindex(x.index); print('E4 (untuned) minus 40/60 bills, same days %+.2f%%/yr t %.2f'%(f.mean()*25200,f.mean()/f.std()*len(f)**.5))
