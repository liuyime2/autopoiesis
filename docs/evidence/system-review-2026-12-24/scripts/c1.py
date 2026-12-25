"""C1 of claims_spec.md: false passes and detection of the replay gate, by planted strength. SYNTHETIC paths."""
import json,sys,os; from concurrent.futures import ProcessPoolExecutor; from pathlib import Path
from autopoiesis.research import replay_rsi as G; from autopoiesis.replay import load_bars; from datetime import date
RT=Path(os.environ.get('AUTOPOIESIS_RUNTIME','runtime/autopoiesis')); Z=[dict(signal='z_score',lookback=5,threshold_pct=.5,when_above='BUY',when_below='SELL',quantity=1,confidence=.7)]
def tape():
    f=sorted((RT/'replay').glob('AAPL_1Day_adjall_*.json'))[-1]; b=[G.Bar(x.timestamp,x.close) for x in load_bars(f) if x.timestamp.date()<date(2025,11,1)]; r=[b[i].price/b[i-1].price-1 for i in range(1,len(b))]; m=sum(r)/len(r); return b,[x-m for x in r]
B=None
def init():
    global B; B=tape()
def single(a):
    s,k=a; q=G.screen_rule_candidates({'SYN':G.synthetic_bars(*B,s,k)},candidates=Z,n_folds=6,min_oos_trades=5,seed=s,source_label='synthetic_c1'); return k,bool(q and q[0].verdict==G.PASS_REPLAY_RSI),bool(q and q[0].oos_return_pct>0)
def search(s):
    q=G.screen_rule_candidates({'SYN':G.synthetic_bars(*B,s,0.)},n_folds=6,min_oos_trades=5,seed=s,source_label='synthetic_c1_search'); return any(x.verdict==G.PASS_REPLAY_RSI for x in q),any(x.oos_return_pct>0 for x in q)
def w(k,n,z=1.96): p=k/n; c=p+z*z/2/n; h=z*(p*(1-p)/n+z*z/4/n/n)**.5; return (c-h)/(1+z*z/n),(c+h)/(1+z*z/n)
if __name__=='__main__':
    K=(0.,.05,.1,.2,.4,.8); J=[(20261224+i+100000*j,k) for j,k in enumerate(K) for i in range(400)]
    with ProcessPoolExecutor(24,initializer=init) as p: A=list(p.map(single,J,chunksize=8)); Sx=list(p.map(search,range(777000,777100)))
    print('SYNTHETIC. planted/yr | gate passes [95% Wilson] | ungated accepts')
    for k in K: g=[x for x in A if x[0]==k]; n=len(g); a=sum(x[1] for x in g); u=sum(x[2] for x in g); print('%4.0f%% | %d/%d = %.1f%% [%.1f, %.1f] | %d = %.1f%%'%(k*100,a,n,a/n*100,*[100*v for v in w(a,n)],u,u/n*100))
    a=sum(x[0] for x in Sx); u=sum(x[1] for x in Sx); print('search of 72 rules on no-signal paths: gate passes any %d/100 [%.1f, %.1f]; ungated accepts any %d/100'%(a,*[100*v for v in w(a,100)],u))
