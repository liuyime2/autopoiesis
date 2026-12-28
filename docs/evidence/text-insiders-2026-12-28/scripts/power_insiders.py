"""Power and sign of insider_net on DEV with company labels shuffled: REAL returns and reports, SYNTHETIC pairing.
The true pairing is never evaluated. Usage: python power_insiders.py <replay folder> <shuffles>"""
import json, sys, multiprocessing as mp
from pathlib import Path
import numpy as np
sys.path.insert(0,'tools')
import signal_breadth as tool
from autopoiesis.research import breadth
R=Path(sys.argv[1])
SIG=breadth.parse_signal({"combine":"sum","terms":[{"field":"insider_net","window":126,"sign":1}]})
def one(seed):
    rng=np.random.default_rng(seed); names=[s for s in TRUE]; other=rng.permutation(len(names))
    while (other==np.arange(len(names))).any():
        fixed=np.flatnonzero(other==np.arange(len(names))); j=rng.integers(len(names),size=len(fixed)); 
        for a,b in zip(fixed,j): other[a],other[b]=other[b],other[a]
    panel.insiders={names[i]:TRUE[names[j]] for i,j in enumerate(other)}
    r=breadth.run(panel,lambda p,u,c:breadth.score(p,SIG,u,c),start,end,bases=B)
    out=[breadth.judge(r['daily'])['se_pct'],float(r['gain'].mean())]
    for e in (0,3,5,7): out.append(breadth.judge(r['daily']+e/100/breadth.TOP_TENTH*r['gain']/252)['p_one_sided'])
    return out
if __name__=='__main__':
    panel,start,end=tool.load('dev',R,workers=6)
    breadth.attach_insiders(panel,json.loads((R/'insiders.json').read_text()))
    members={panel.symbols[c] for t in range(start,end,5) for c in panel.members(t-1)}
    TRUE={s:v for s,v in panel.insiders.items() if s in members}; B={}
    one(0)
    with mp.get_context('fork').Pool(8) as pool: Z=np.array(pool.map(one,range(1,int(sys.argv[2])+1)))
    print('shuffles',len(Z),'| s.e. %.2f%%/yr'%Z[:,0].mean(),'| exposure to own score, all positive:',bool((Z[:,1]>0).all()),'%.2f'%Z[:,1].mean())
    for e,k in zip((0,3,5,7),range(2,6)): print('edge %d%%/yr for the top tenth: p<0.05 %.0f%%, p<0.01 %.0f%%'%(e,100*(Z[:,k]<.05).mean(),100*(Z[:,k]<.01).mean()))
