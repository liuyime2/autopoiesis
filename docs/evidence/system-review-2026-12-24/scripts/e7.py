import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
from sim import *; import pandas as pd; from ff import mkt as FM,rf as FR,d10,st; from e3 import vt
dts=pd.to_datetime(cal[start:]); M=FM.reindex(dts); r=FR.reindex(dts); print('market days missing',int(M.isna().sum())); M=M.fillna(0); r=r.fillna(r.mean())
x=pd.Series(sim(score(V7W),tr=1)[1],dts); xt=pd.Series(sim(score(V7W))[1],dts); iv=pd.Series(sim(score(V7W),weight='iv')[1],dts)
def pr(n,y,b=M):
    s=st(y,b); yr=len(y)/252; print(n.ljust(44),'end $%.0fk'%(100*(1+y).prod()),' '.join(f'{q}={v:+.2f}' if q in('Sh','beta','t_alpha') else f'{q}={v:+6.1%}' for q,v in s.items()))
def go(M,r,xt,iv,sl):
    pr('SPY-like market 100%',M,M); pr('today: 30% v7, 20% vol sleeve, 50% idle 0%',.3*xt+.2*sl,M); pr('same, idle cash in T-bills',.3*xt+.2*sl+.5*r,M)
    pr('30% v7 + 70% market',.3*xt+.7*M,M); pr('60% v7 + 40% market',.6*xt+.4*M,M); pr('100% v7',xt,M)
    for t in (.10,.12,.15,.18): pr(f'v7 vol-target {t:.0%}, rest T-bills',vt(xt,t)[0],M)
    pr('v7 inv-vol 100%',iv,M); c=.6*xt+.4*M; pr('60/40 v7+market, vol-target 15%',vt(c,.15)[0],M); pr('60/40 v7+market, vol-target 12%',vt(c,.12)[0],M)
if __name__=='__main__':
    import e3
    e3.rf=r; print('--- DEV 2021-08..2025-10'); go(M,r,xt,iv,vt(M,.10)[0])
    print('--- 2000-01..2020-06, momentum decile standing in for v7 (never used to design v7)'); a,b='2000-01','2020-06'; e3.rf=FR
    m=d10.iloc[:,9]; go(FM[a:b],FR[a:b],m[a:b],m[a:b],vt(FM,.10)[0][a:b])
    # exposure-matched reading of the live claim
    import pickle; d=pickle.load(open(S+'/live.pkl','rb'))['marks']; e=np.array([q.equity for q in d]); sp=np.array([q.spy for q in d]); re,rs=np.diff(e)/e[:-1],np.diff(sp)/sp[:-1]; be=np.cov(re,rs)[0,1]/rs.var(); al=re-be*rs
    print('live %d days: account %+.2f%%, SPY %+.2f%%; beta %.2f; alpha %+.2f%% over the period, t=%.2f'%(len(re),100*(e[-1]/e[0]-1),100*(sp[-1]/sp[0]-1),be,al.sum()*100,al.mean()/al.std(ddof=1)*len(al)**.5))
    big=np.argsort(-al)[:5]; print('alpha without its best 5 days %+.2f%%'%(100*(al.sum()-al[big].sum())),[str(d[i+1].day) for i in big])
