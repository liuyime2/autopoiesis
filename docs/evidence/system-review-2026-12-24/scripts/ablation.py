"""A1 and A2 of ablation_spec.md: the replay gate on SPY and IWM paths, and with each layer removed alone. SYNTHETIC paths."""
import json,sys; from concurrent.futures import ProcessPoolExecutor
from c1 import G,Z,RT,load_bars,date,w
L=['trades','overfit','return','cost','bootstrap','rule count']; B={}; CAP={}
def tape(sym):
    f=sorted((RT/'replay').glob(sym+'_1Day_adjall_*.json'))[-1]; b=[G.Bar(x.timestamp,x.close) for x in load_bars(f) if x.timestamp.date()<date(2025,11,1)]; r=[b[i].price/b[i-1].price-1 for i in range(1,len(b))]; m=sum(r)/len(r); return b,[x-m for x in r]
def init():
    for s in ('SPY','IWM'): B[s]=tape(s)
    wf0,br0,CAP['wf'],CAP['br']=G.run_walk_forward,G.bar_returns_from_decisions,[],[]
    def wf(*a,**k): r=wf0(*a,**k); CAP['wf'].append((k['strategy_id'],r)); return r
    def br(*a,**k): r=br0(*a,**k); CAP['br'].append(r); return r
    G.run_walk_forward,G.bar_returns_from_decisions=wf,br
def flags(e,wf,x3):
    """The gate's own conditions, one flag a layer: True means that layer rejects the rule."""
    m=[f for f in wf.folds if f.train_bars==f.test_bars] or wf.folds
    if not m: return None
    i=sum(f.in_sample.return_pct for f in m)/len(m); o=sum(f.out_of_sample.return_pct for f in m)/len(m); s={x.scenario:x.survived for x in wf.stress}
    sig=lambda p: not(p<.05 and e.oos_ci_low>0 and e.oos_mean_excess>0)
    return [wf.oos_trades<5,(i>0 and o<i*.5) or sum(f.degraded for f in m)>len(m)//2,wf.oos_return_pct<=0,not(s.get('baseline_costs',True) and s.get('costs_x3',True) and x3>0),sig(e.holm_p),sig(e.p_two_sided)]
def one(a):
    kind,sym,seed,k=a; CAP['wf'].clear(); CAP['br'].clear()
    q=G.screen_rule_candidates({'SYN':G.synthetic_bars(*B[sym],seed,k)},candidates=Z if kind=='single' else None,n_folds=6,min_oos_trades=5,seed=seed,source_label='synthetic_ablation')
    W={}
    for n,(sid,r) in enumerate(CAP['wf']):
        (_,b),(s3,_)=CAP['br'][2*n],CAP['br'][2*n+1]; W[sid]=(r,sum(x-y for x,y in zip(s3,b))/len(b))
    full=ung=False; drop=[False]*6; bad=0
    for e in q:
        wf,x3=W[e.strategy_id]; f=flags(e,wf,x3); hard=wf.leakage_violations>0 or f is None; ok=not hard and not any(f[:5]); bad+=ok!=(e.verdict==G.PASS_REPLAY_RSI); full|=ok; ung|=e.oos_return_pct>0
        if hard: continue
        for j in range(5): drop[j]|=not any(f[i] for i in range(5) if i!=j)
        drop[5]|=not any(f[:4]) and not f[5]
    return dict(kind=kind,sym=sym,seed=seed,k=k,full=full,ung=ung,drop=drop,bad=bad,rules=len(q))
if __name__=='__main__':
    J=[('search',s,880000+1000*t+i,0.) for t,s in enumerate(('SPY','IWM')) for i in range(200)]+[('single',s,890000+10000*t+1000*j+i,k) for t,s in enumerate(('SPY','IWM')) for j,k in enumerate((0.,.2,.8)) for i in range(400)]
    if len(sys.argv)>2: J=J[:2]+J[-4:]
    with ProcessPoolExecutor(32,initializer=init) as p, open(sys.argv[1],'w') as f:
        A=[]
        for x in p.map(one,J): A.append(x); f.write(json.dumps(x)+'\n'); f.flush()
    pc=lambda n,d:'%d/%d = %.1f%% [%.1f, %.1f]'%(n,d,100*n/d,*[100*v for v in w(n,d)])
    print('SYNTHETIC. rebuilt verdicts that differ from the gate:',sum(x['bad'] for x in A),'of',sum(x['rules'] for x in A))
    for s in ('SPY','IWM','both'):
        for kind,k in (('search',0.),('single',0.),('single',.2),('single',.8)):
            g=[x for x in A if x['kind']==kind and x['k']==k and s in (x['sym'],'both')]
            if g: print('%-4s %-6s planted %2.0f%%/yr | gate passes %s | any positive return accepted %d'%(s,kind,k*100,pc(sum(x['full'] for x in g),len(g)),sum(x['ung'] for x in g)))
    print('layer removed | search false passes added (of no-signal paths) | detection added at 20%/yr and 80%/yr, points')
    for j,n in enumerate(L):
        d=lambda kind,k:[x['drop'][j] and not x['full'] for x in A if x['kind']==kind and x['k']==k]; a=d('search',0.); b=d('single',.2); c=d('single',.8); print('%-10s | +%d/%d | %+.1f %+.1f'%(n,sum(a),len(a),100*sum(b)/max(1,len(b)),100*sum(c)/max(1,len(c))))
