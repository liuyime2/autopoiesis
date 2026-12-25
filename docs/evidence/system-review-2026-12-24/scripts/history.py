"""v7-v8-history-asof.spec: DEV measured the same way first, then the one look at 2017-01..2021-07. REAL returns."""
import sys,json,pathlib,datetime as dt; sys.path[:0]=['src','tools']
import numpy as np; from autopoiesis.research import xsection as X,prereg; from autopoiesis.research.statistics import holm_adjust; from autopoiesis.research.trials import read_trials,record_trial
from run_gate_calibration import load_universe_panel; from run_xsection_v5 import window
R=pathlib.Path(sys.argv[1]); L=R/'breadth_trials.jsonl'; S=pathlib.Path('docs/research/specs/v7-v8-history-asof.spec'); spec,sha,_=prereg.load_verified_spec(S,R/'preregistered')
if any(r.get('spec_sha256')==sha for r in read_trials(L,strict=True)): sys.exit('already opened; it is not read twice')
def series(cache,before,a,b):
    p,_=load_universe_panel(R/'replay'/cache,before,500,5,16); s,e=window(p['calendar'],a,b); o={}
    for n,F,K,B,T in (('v7',X.V7,X.V7_KEEP,X.V7_BUFFER,X.V7_TRANCHES),('v8',X.V8,X.V8_KEEP,X.V8_BUFFER,X.V8_TRANCHES)):
        m,x,st=X.overlapping_tranche_series(p,s,e,next(iter(F.values())),keep=K,buffer_mult=B,tranches=T,cost=.002); o[n]=np.array(x),st['mean_turnover']*252
    return np.array(m),o
def al(x,m,ix=None):
    if ix is None: b=np.cov(x,m)[0,1]/m.var(ddof=1); return (x.mean()-b*m.mean())*25200,b
    x,m=x[ix],m[ix]; mm=m.mean(1,keepdims=True); b=((x-x.mean(1,keepdims=True))*(m-mm)).mean(1)/m.var(1); return (x.mean(1)-b*mm[:,0])*25200
def draws(n): g=np.random.default_rng(20261225); return ((g.integers(0,n,(4000,n//21+1))[:,:,None]+np.arange(21))%n).reshape(4000,-1)[:,:n]
def table(t,m,o,dev=None):
    ix=draws(len(m)); r={}
    for n,(x,to) in o.items():
        a,b=al(x,m); q=al(x,m,ix); lo,hi=np.quantile(q,[.025,.975]); eq=np.cumprod(1+x); r[n]=dict(alpha=a,lo=lo,hi=hi,p=2*min((q<=0).mean(),(q>=0).mean()))
        print(t,n,'alpha %+.1f%%/yr [%+.1f, %+.1f] p %.3f | excess %+.1f%% beta %.2f one-way turnover %.1f/yr drawdown %.0f%%'%(a,lo,hi,r[n]['p'],(x-m).mean()*25200,b,to,(eq/np.maximum.accumulate(eq)-1).min()*100))
    d=o['v8'][0]-o['v7'][0]; q=d[ix].mean(1)*25200; print(t,'v8 minus v7 %+.1f%%/yr [%+.1f, %+.1f]'%(d.mean()*25200,*np.quantile(q,[.025,.975])))
    return r
dev=table('DEV    ',*series('universe-1Day-adjall',dt.date(2025,11,1),dt.date(2021,8,2),dt.date(2025,10,31)))
if '--open' not in sys.argv: sys.exit('dev only; pass --open for the one look')
assert record_trial(dict(name=S.stem,spec_sha256=sha,family=spec['family'],phase='history',verdict='OPENED'),path=L)
h=table('HISTORY',*series('universe-2016-asof-all',dt.date(2021,7,31),dt.date(2017,1,3),dt.date(2021,7,30)))
for (n,r),q in zip(h.items(),holm_adjust([r['p'] for r in h.values()])):
    v='CONFIRMED' if q<.05 and r['alpha']>0 else 'CONTRADICTED' if r['hi']<0 or not r['lo']<=dev[n]['alpha']<=r['hi'] else 'NOT SHOWN'
    print('VERDICT',n,v,'Holm p %.3f; DEV alpha %+.1f%% is %s the interval'%(q,dev[n]['alpha'],'inside' if r['lo']<=dev[n]['alpha']<=r['hi'] else 'outside')); record_trial(dict(name=f'{S.stem}:{n}',spec_sha256=sha,family=spec['family'],phase='history',verdict=v,holm_p=q,**r),path=L)
