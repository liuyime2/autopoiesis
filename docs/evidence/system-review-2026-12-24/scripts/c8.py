"""proposer_spec.md, step 2: both arms through the registered tool, then the 300-signal yardstick. REAL dev returns."""
import sys,json,pathlib,functools,contextlib,io,multiprocessing as mp; sys.path[:0]=['src','tools']
import signal_breadth as tool; import numpy as np; from autopoiesis.research import breadth; from autopoiesis.research.trials import read_trials
D=pathlib.Path('docs/evidence/system-review-2026-12-24/proposals'); R=pathlib.Path(sys.argv[1])
real=functools.lru_cache(None)(tool.load); tool.load=lambda phase,replay,workers=16:real(phase,replay)
B={}; ev=breadth.evaluate; tool.breadth.evaluate=lambda p,s,a,b,bases=None:ev(p,s,a,b,bases=B)
for arm in ('model','random'):
    for f in sorted(D.glob(arm+'-*.spec')):
        with contextlib.redirect_stdout(io.StringIO()) as o: tool.main(['--phase','dev','--spec',str(f),'--registry',str(R/'preregistered'),'--replay',str(R/'replay'),'--ledger',str(R/'breadth_trials.jsonl')])
        print(o.getvalue().strip())
p,s,e=real('dev',R/'replay'); Y=[json.loads(l) for l in (D/'yardstick.json').read_text().splitlines()]
def one(q): r=ev(p,q,s,e,bases=B); return r['t'],r['annual_pct'],r['net_annual_pct']
with mp.get_context('fork').Pool(8) as pool: Z=np.array(pool.map(one,Y,chunksize=4))
T={a:np.array([[r['t'],r['net_annual_pct']] for r in read_trials(R/'breadth_trials.jsonl') if r.get('family')=='proposer-'+a]) for a in ('model','random')}
g=np.random.default_rng(20261225); G=np.array([Z[g.choice(300,10,replace=False),0].mean() for _ in range(2000)])
print('mean t: model %.2f, random ten %.2f, yardstick %.2f (sd of a single t %.2f)'%(T['model'][:,0].mean(),T['random'][:,0].mean(),Z[:,0].mean(),Z[:,0].std()))
print('groups of ten random signals at or above the model: p = %.3f | best t: model %.2f, random %.2f, yardstick of 300 %.2f'%((G>=T['model'][:,0].mean()).mean(),T['model'][:,0].max(),T['random'][:,0].max(),Z[:,0].max()))
print('yardstick with one-sided p<5%%: %.1f%%, t<-1.68: %.1f%% | positive after 10 bps a dollar: model %d/10, random %d/10, yardstick %.0f%%'%((Z[:,0]>1.68).mean()*100,(Z[:,0]<-1.68).mean()*100,(T['model'][:,1]>0).sum(),(T['random'][:,1]>0).sum(),(Z[:,2]>0).mean()*100))
np.savetxt(D/'yardstick_scores.csv',Z,fmt='%.4f',delimiter=',',header='t,annual_pct,net_annual_pct')
