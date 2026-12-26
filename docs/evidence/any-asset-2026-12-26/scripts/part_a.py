"""spec.md part A and B2. REAL prices to 2025-10-31."""
import os,sys; sys.path.insert(0,os.environ['LAB'])
import numpy as np,pandas as pd; import ff
C=pd.read_pickle('funds.pkl'); C=C[C.SPY.notna()].ffill(); rf=ff.rf.reindex(C.index).fillna(0.)
print('days without a T-bill rate',int(ff.rf.reindex(C.index).isna().sum()))
def alpha(x,m,n=4000,seed=20261226,B=21):
    x,m=np.asarray(x),np.asarray(m); L=len(x); b=np.cov(x,m)[0,1]/m.var(ddof=1); a=(x.mean()-b*m.mean())*25200
    g=np.random.default_rng(seed); q=[]
    for _ in range(8):
        ix=((g.integers(0,L,(n//8,L//B+1))[:,:,None]+np.arange(B))%L).reshape(n//8,-1)[:,:L]; X,M=x[ix],m[ix]; mm=M.mean(1,keepdims=True)
        be=((X-X.mean(1,keepdims=True))*(M-mm)).mean(1)/M.var(1); q.append((X.mean(1)-be*mm[:,0])*25200)
    q=np.concatenate(q); return a,b,np.quantile(q,.025),np.quantile(q,.975),2*min((q<=0).mean(),(q>=0).mean())
def sim(P,rate,weigh,start,cost=1e-3):
    """weigh(i) uses closes up to row i, the last session of a month; traded at the close of row i+1."""
    V=P.values; R=np.nan_to_num(P.pct_change(fill_method=None).values); r=rate.values; idx=P.index; per=idx.to_period('M'); s=idx.searchsorted(pd.Timestamp(start)); w=np.zeros(V.shape[1]); tgt=None; out=[]; to=0.; ex=[]
    last=max(i for i in range(s) if per[i]!=per[i+1]); tgt=weigh(last)
    for i in range(s-1,len(idx)):
        g=w@R[i]+(1-w.sum())*r[i]; w=w*(1+R[i])/(1+g); c=0.
        if tgt is not None: t=np.abs(tgt-w).sum(); c=cost*t; to+=t/2; w=tgt.copy(); tgt=None
        if i+1<len(idx) and per[i]!=per[i+1]: tgt=weigh(i)
        out.append(g-c); ex.append(w.sum())
    return pd.Series(out[1:],idx[s:]),to/(len(out)-1)*252,float(np.mean(ex))
def funds(cols):
    P=C[cols]; V=P.values; R=P.pct_change(fill_method=None).values; cr=np.cumsum(np.log1p(rf.values)); n=np.cumsum(~np.isnan(V),0)
    el=lambda i: n[i]>=253
    def up(i): return V[i]/V[i-252]-1>np.expm1(cr[i]-cr[i-252])
    def bal(i): e=el(i); w=np.zeros(len(cols)); w[e]=1/R[i-62:i+1][:,e].std(0); return w/w.sum()
    def trend(i): return np.where(el(i)&up(i),bal(i),0.)
    def rot(i):
        x=np.where(el(i),V[i]/V[i-252]-1,-9.); k=np.argsort(-x,kind='stable')[:4]; w=np.zeros(len(cols)); w[k]=.25; return np.where(up(i),w,0.)
    return P,bal,trend,rot
ALL=list(C.columns); SAFE=['TLT','IEF','LQD','TIP','GLD','DBC']; P,bal,trend,rot=funds(ALL); Q,_,ts,_=funds(SAFE); PX=C[['SPY']+SAFE]
S0='2005-01-03'; acct=lambda i: np.concatenate([[.4],.6*ts(i)]); fix=lambda *w:(lambda i:np.array(w))
E={'E1 BALANCED':sim(P,rf,bal,S0),'E2 TREND':sim(P,rf,trend,S0),'E3 ROTATE':sim(P,rf,rot,S0),'E4 ACCOUNT':sim(PX,rf,acct,S0)}
spy=sim(C[['SPY']],rf,fix(1.),S0)[0]; base=sim(C[['SPY']],rf,fix(.4),S0); now=sim(C[['SPY','TLT']],rf,fix(.4,.19),S0); nw=now[0]-.23*rf.reindex(now[0].index)
I=ff.rd('49_Industry_Portfolios_Daily.csv')[:'2025-10-31']; IP=(1+I.fillna(0)).cumprod(); IV=IP.values; ok=I.notna().rolling(253).sum().values>=253; irf=ff.rf.reindex(I.index)
def ind(i):
    x=np.where(ok[i],IV[i-21]/IV[i-252]-1,-9.); w=np.zeros(IV.shape[1]); w[np.argsort(-x,kind='stable')[:10]]=.1; return w
E['E5 INDUSTRY']=sim(IP,irf,ind,'1963-07-01')
def line(n,x,mk,r,to=None,ex=None,split=None):
    e=x-r.reindex(x.index); m=(mk-r).reindex(x.index); a,b,lo,hi,p=alpha(e,m); eq=(1+x).cumprod(); h=[alpha(e[s],m[s],n=80)[0] for s in ((slice(None,split),slice(pd.Timestamp(split)+pd.Timedelta(days=1),None)) if split else ())]
    print(n.ljust(34),'CAGR %5.1f%% Sharpe %.2f worst fall %.0f%% beta %.2f alpha %+.2f%% [%+.2f, %+.2f] p %.4f'%((eq.iloc[-1]**(252/len(x))-1)*100,e.mean()/e.std()*252**.5,(eq/eq.cummax()-1).min()*100,b,a,lo,hi,p),'halves',['%+.2f'%q for q in h],'' if to is None else 'turnover %.1f invested %.0f%%'%(to,ex*100)); return a,p,h
res={}
print('SPY years',spy.index[0].date(),spy.index[-1].date(),len(spy)); line('SPY',spy,C.SPY.pct_change(fill_method=None),rf)
for k,(x,to,ex) in E.items():
    res[k]=line(k,x,C.SPY.pct_change(fill_method=None) if k!='E5 INDUSTRY' else ff.mkt,rf if k!='E5 INDUSTRY' else ff.rf,to,ex,'2015-12-31' if k!='E5 INDUSTRY' else '1999-12-31')
line('French market 1963-',ff.mkt['1963-07-01':'2025-10-31'],ff.mkt,ff.rf)
ks=sorted(res,key=lambda k:res[k][1]); adj=0.; print('--- verdicts')
for j,k in enumerate(ks):
    adj=max(adj,min(1.,res[k][1]*(len(ks)-j))); a,p,h=res[k]; print(k,'Holm p %.4f'%adj,'SHOWN' if adj<.05 and a>0 and min(h)>0 else 'NOT SHOWN')
print('--- reported: the 40% stock account'); sp=C.SPY.pct_change(fill_method=None)
line('40% SPY, 60% bills',base[0],sp,rf,split='2015-12-31'); line('40% SPY, 19% TLT, 18% bills, 23% idle',nw,sp,rf,split='2015-12-31'); line('E4 ACCOUNT',E['E4 ACCOUNT'][0],sp,rf,split='2015-12-31')
d=E['E4 ACCOUNT'][0]-base[0]; print('E4 minus 40/60 bills, by year %',(d.groupby(d.index.year).sum()*100).round(1).to_dict())
print('--- reported: alpha after also removing IEF')
ie=C.IEF.pct_change(fill_method=None)
for k in list(E)[:4]:
    x=E[k][0]; r=rf.reindex(x.index); A=np.column_stack([np.ones(len(x)),(sp.reindex(x.index)-r),(ie.reindex(x.index)-r)])
    for a,b in ((None,None),(None,'2015-12-31'),('2016-01-01',None)):
        s=slice(a,b); i=x.index.get_indexer(x[s].index); y=(x-r).values[i]; c,*_=np.linalg.lstsq(A[i],y,rcond=None); u=y-A[i]@c; se=(u.var()*np.linalg.inv(A[i].T@A[i])[0,0])**.5; print(k,s.start or '2005',s.stop or '2025-10','alpha %+.2f%% t %.2f stock beta %.2f bond beta %.2f'%(c[0]*25200,c[0]/se,c[1],c[2]))
print('--- B2: French momentum deciles 1963-07 to 2025-10, equal mix of the top n, gross')
D=ff.d10['1963-07-01':'2025-10-31']
for a in ('1963-07-01','2000-01-01'):
    for n in (1,2,3,5,10): line(f'{a[:4]} top {n} of 10',D.iloc[:,10-n:].mean(axis=1)[a:],ff.mkt,ff.rf)
pd.DataFrame({k:v[0] for k,v in E.items()}).to_pickle('a.pkl')
