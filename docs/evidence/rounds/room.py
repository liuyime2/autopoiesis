"""How much could better code earn? SYNTHETIC: six effects of 4% a year planted on basic signals, companies' scores shuffled.
Compared on the same worlds: the learner, one that knows the true effects from the first day, and both without any cost to trade."""
import sys; sys.path[:0]=['src','tools']
import dataclasses, multiprocessing, numpy as np
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import rounds as R, own_alpha as L, signal_breadth
rp=signal_breadth.REPLAY if len(sys.argv)<2 else Path(sys.argv[1])
from autopoiesis.research import alpha_loop, own_alpha as O
W=48
def go(seed):
    steps=T.steps(seed); n=len(T.panel.symbols); rng=np.random.default_rng((20261230,seed)); p=np.zeros(len(T.signs))
    p[rng.choice(np.flatnonzero(T.signs==0),6,replace=False)]=4/100/L.breadth.TOP_TENTH*rng.choice((-1.,1.),6)
    true=np.mean([s.weights.T@(s.scores@p/252) for s in steps],axis=0)
    whole=np.concatenate([s.returns for s in steps]); cov=np.cov(whole,rowvar=False); cov+=np.eye(len(cov))*np.trace(cov)/len(cov)*.02
    knows=lambda past,traded,how: O.signed_mix(true,cov,how.cost*traded)
    learns=O.believer(T.signs,1.0); out=[]
    free=dataclasses.replace(T.how,cost=0.0); half=dataclasses.replace(T.how,cost=T.how.cost/2)
    for how,b in ((T.how,learns),(T.how,knows),(half,learns),(free,learns),(free,knows)):
        g=alpha_loop.combine(steps,n,J,how,planted=p,believe=b); v=alpha_loop.verdict(g['net']); out.append((v['annual_pct'],v['annual_pct']/v['se_pct'],L.passes(v),(g['gross']-g['net']).mean()*25200))
    return out
if __name__=='__main__':
    T,J=R.load('dev',rp,R.published_signals(),R.Setting(ranks=(0,1500),even_risk=True,factors=20,bps=20),24)
    print('judged days',T.end-J,'members at the middle',len(T.bases[sorted(T.bases)[len(T.bases)//2]][0]),flush=True)
    with ProcessPoolExecutor(24,mp_context=multiprocessing.get_context('fork')) as x: a=np.array(list(x.map(go,range(900000,900000+W))),float)
    for i,name in enumerate(('learner','knows the truth','learner, half the cost','learner, no cost','knows the truth, no cost')):
        m=a[:,i].mean(0); se=a[:,i].std(0,ddof=1)/W**.5
        print(f'{name:26s} earns {m[0]:.2f}% (s.e. {se[0]:.2f}) | {m[1]:.2f} standard errors ({se[1]:.2f}) | found {100*m[2]:.0f}% | pays {m[3]:.2f}% to trade')
