"""etf_spec.md: the registered test, its check, and the figures reported beside it. REAL bars to 2025-10-31."""
import os,json,contextlib,io,numpy as np,pandas as pd
with contextlib.redirect_stdout(io.StringIO()): from e11 import X,FM,FR
LAB=os.environ.get('LAB','runtime/lab'); raw=json.load(open(LAB+'/etf.json')); C=pd.DataFrame({s:pd.Series({pd.Timestamp(d):c for d,c in b}) for s,b in raw.items()}).sort_index(); C=C.loc[C.SPY.notna()]; C=C.ffill(); R0=C.pct_change(fill_method=None); rf=FR.reindex(C.index).fillna(0); SPY=R0.SPY
print('sessions',len(C),C.index[0].date(),C.index[-1].date(),'| largest one-day move',R0.abs().max().round(3).to_dict())
def mix(cols,a=None,cost=1e-3):
    r=R0[cols].dropna(); r=r.loc[a:] if a else r; mon=r.index.to_period('M'); w=np.zeros(len(cols)); o=[]; t=1/len(cols)
    for i in range(len(r)):
        c=0.
        if i==0 or mon[i]!=mon[i-1]: c=cost*np.abs(t-w).sum(); w=np.full(len(cols),t)
        q=r.values[i]; g=w@q; o.append(g-c); w=w*(1+q)/(1+g)
    return pd.Series(o,r.index)
def adj(x):
    y=(x-rf.reindex(x.index)); m=(SPY-rf).reindex(x.index); b=np.cov(y,m)[0,1]/m.var(); return y-b*m,b
def line(n,x):
    a,b=adj(x); v=a.values; L=len(v); g=np.random.default_rng(20261224); q=np.array([v[((g.integers(0,L,L//21+1)[:,None]+np.arange(21))%L).ravel()[:L]].mean() for _ in range(4000)])*25200; e=x-rf.reindex(x.index); eq=(1+x).cumprod(); lo,hi=np.quantile(q,[.025,.975])
    print(n.ljust(30),'CAGR %5.1f%% Sharpe %.2f DD %.0f%% beta %.2f alpha %+.2f%% [%+.2f, %+.2f] t %.2f p %.3f'%((eq.iloc[-1]**(252/L)-1)*100,e.mean()/e.std()*252**.5,(eq/eq.cummax()-1).min()*100,b,v.mean()*25200,lo,hi,v.mean()/v.std()*L**.5,2*min((q<=0).mean(),(q>=0).mean()))); return lo
P=mix(['MTUM','QUAL','VLUE']); s=SPY.dropna(); eq=(1+s).cumprod(); e=s-rf.reindex(s.index); print('SPY'.ljust(30),'CAGR %5.1f%% Sharpe %.2f DD %.0f%%'%((eq.iloc[-1]**(252/len(s))-1)*100,e.mean()/e.std()*252**.5,(eq/eq.cummax()-1).min()*100))
lo=line('PRIMARY MTUM+QUAL+VLUE',P); print('verdict:','SHOWN' if lo>0 else 'NOT SHOWN')
print('--- check: does each fund carry its source? (market-adjusted correlation)')
for f,k in (('MTUM','momentum'),('QUAL','profitability'),('VLUE','value'),('SPMO','momentum'),('SPHQ','profitability'),('RPV','value'),('JMOM','momentum'),('JQUA','profitability'),('JVAL','value')):
    a=adj(R0[f].dropna())[0]; y=(X[k]-FR).reindex(a.index); m=(FM-FR).reindex(a.index); ok=y.notna()&m.notna(); y,m,a=y[ok],m[ok],a[ok]; print('  ',f,k,'%.2f'%np.corrcoef(a,y-np.cov(y,m)[0,1]/m.var()*m)[0,1])
print('--- reported, not judged'); line('published composite, same days',(X['composite']).reindex(R0.index[1:]).dropna())
for k in ('momentum','profitability','value'): line('  published '+k,X[k].reindex(R0.index[1:]).dropna())
line('SPMO+SPHQ+RPV',mix(['SPMO','SPHQ','RPV'])); line('JMOM+JQUA+JVAL (2017-11 on)',mix(['JMOM','JQUA','JVAL']))
for f in ('MTUM','QUAL','VLUE'): line(f,R0[f].dropna())
print('--- DEV 2021-08..2025-10 with v8 (v8 was chosen on these days)')
with contextlib.redirect_stdout(io.StringIO()): from v8 import v8
r4={'mom':1,'imom':1,'rev1':.125,'rev5':.125}; V=sum(v8(phase=p,facs=r4,buf=3,target=None)[0] for p in range(5))/5; E=mix(['MTUM','QUAL','VLUE'],'2021-08-02'); ix=V.index.intersection(E.index); V,E=V[ix],E[ix]
line('v8',V); line('ETF composite',E); line('half and half',.5*V+.5*E); print('correlation of market-adjusted returns %.2f'%np.corrcoef(adj(V)[0],adj(E)[0])[0,1])
print('--- EXPLORATORY, after the verdict: published composite alpha against the published market, by period')
for a,b in (('1963-07','1999-12'),('2000-01','2015-12'),('2016-01','2025-10')):
    y=(X['composite']-FR)[a:b].dropna(); m=(FM-FR).reindex(y.index); z=(y-np.cov(y,m)[0,1]/m.var()*m).values; print('  ',a,b,'alpha %+.2f%% t %.2f'%(z.mean()*25200,z.mean()/z.std()*len(z)**.5))
