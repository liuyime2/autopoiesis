"""SYNTHETIC effects of 4% a year on 6 conditions. Found with those ideas on the table, without them, and with 6 wrong ones? And what do 6 useless ideas cost when the effects are on basic signals?"""
import sys; sys.path[:0]=['src','tools']
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import multiprocessing, numpy as np, rounds as R, own_alpha as L, signal_breadth
from autopoiesis.research import alpha_loop, breadth, explore
rp=signal_breadth.REPLAY if len(sys.argv)<2 else Path(sys.argv[1])
def go(job):
    seed,case=job; steps=T.steps(seed); n=T.basic; p=np.zeros(n+12); rng=np.random.default_rng((5,seed)); sg=rng.choice((-1.,1.),6)*4/100/breadth.TOP_TENTH
    if case.startswith('cond'): p[n:n+6]=sg
    else: p[rng.choice(np.flatnonzero(T.signs[:n]==0),6,replace=False)]=sg
    use={'cond, right ideas':range(n+6),'cond, none':range(n),'cond, wrong ideas':[*range(n),*range(n+6,n+12)],'basic, none':range(n),'basic, useless ideas':[*range(n),*range(n+6,n+12)]}[case]
    c=np.array(list(use)); from autopoiesis.research import own_alpha as O
    part=[alpha_loop.Step(s.t,s.stop,s.month,s.cols,s.weights[:,c],s.scores[:,c],s.returns[:,c]+s.weights[:,c].T@(s.scores@p/252),s.traded[c]) for s in steps]
    v=alpha_loop.verdict(alpha_loop.combine(part,len(T.panel.symbols),J,T.how,believe=O.believer(T.signs[c],1.0))['net']); return v['annual_pct'],L.passes(v)
if __name__=='__main__':
    ideas=explore.by_chance(np.random.default_rng(11),12); T,J=R.load('dev',rp,R.published_signals(),R.Setting(even_risk=True,ideas=tuple(ideas)),16)
    cases=['cond, right ideas','cond, none','cond, wrong ideas','basic, none','basic, useless ideas']
    with ProcessPoolExecutor(16,mp_context=multiprocessing.get_context('fork')) as x: out=list(x.map(go,[(s,c) for c in cases for s in range(700000,700096)]))
    for i,c in enumerate(cases): o=out[i*96:(i+1)*96]; print(c,'| found %.0f%%'%(100*np.mean([b for _,b in o])),'| earns %.2f%% a year'%np.mean([a for a,_ in o]),flush=True)
