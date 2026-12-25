import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Overlay design on data that ends BEFORE our DEV window (1963-07..2020-06), then one read on 2020-07+."""
from ff import *
def line(n,x,b): s=st(x,b); return n.ljust(34)+' '.join(f'{q}={v:+.2f}' if q in('Sh','beta','t_alpha') else f'{q}={v:+6.1%}' for q,v in s.items())
def vt(x,target,n=63,cap=1.0,ew=False,cost=3e-4,band=.1):
    e=x-rf; v=(e.ewm(halflife=21).std() if ew else e.rolling(n).std()).shift(1)*252**.5; w=(target/v).clip(upper=cap).fillna(cap)
    if band:
        q=[];c=w.iloc[0]
        for z in w.values:
            if abs(z-c)>band*max(c,1e-9): c=z
            q.append(c)
        w=pd.Series(q,w.index)
    return w*x+(1-w)*rf-cost*w.diff().abs().fillna(0),w
if True: mom=d10.iloc[:,9]; big=m25.iloc[:,24]
def trend(x,b=mkt,n=200): p=(1+b).cumprod(); on=(p>p.rolling(n).mean()).shift(1).fillna(True); return x.where(on,rf)-3e-4*on.astype(int).diff().abs().fillna(0)
if __name__=="__main__":
  for a,z in (('1963-07','2020-06'),('2000-01','2020-06'),('2020-07','2026-10')):
      print('==',a,z); g=lambda x:x[a:z]
      P={'market':mkt,'mom D10':mom,'market volT12 cap1':vt(mkt,.12)[0],'market volT15 cap1.0':vt(mkt,.15)[0],'mom volT12':vt(mom,.12)[0],'mom volT15':vt(mom,.15)[0],'mom volT20':vt(mom,.20)[0],'mom volT15 ewm':vt(mom,.15,ew=True)[0],'mom trend200':trend(mom),'50 mkt/50 mom':.5*mkt+.5*mom}
      P['50/50 volT12']=vt(P['50 mkt/50 mom'],.12)[0]; P['50/50 volT15']=vt(P['50 mkt/50 mom'],.15)[0]
      for k,x in P.items(): print(line(k,g(x),g(mkt)))
