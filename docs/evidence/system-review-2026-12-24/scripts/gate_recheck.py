"""After the overfit check was removed: does the shipped gate decide as ablation.py predicted? SYNTHETIC paths.

argv[1] is the per-path output of ablation.py. Reruns every single-rule path and each search that passed
with or without the overfit layer; a search outside that set had no rule passing either way."""
import json,sys; from concurrent.futures import ProcessPoolExecutor
import ablation as A; from c1 import G,Z
def one(x):
    q=G.screen_rule_candidates({'SYN':G.synthetic_bars(*A.B[x['sym']],x['seed'],x['k'])},candidates=Z if x['kind']=='single' else None,n_folds=6,min_oos_trades=5,seed=x['seed'],source_label='synthetic_recheck')
    return any(e.verdict==G.PASS_REPLAY_RSI for e in q)
if __name__=='__main__':
    X=[json.loads(l) for l in open(sys.argv[1])]; want=lambda x:x['full'] or x['drop'][1]; T=sorted((x for x in X if x['kind']=='single' or want(x)),key=lambda x:x['kind'])
    with ProcessPoolExecutor(32,initializer=A.init) as p: got=list(p.map(one,T))
    print('SYNTHETIC. paths rerun %d (%d searches), decided differently from the prediction: %d'%(len(T),sum(x['kind']=='search' for x in T),sum(g!=want(x) for g,x in zip(got,T))))
    for kind,k in (('search',0.),('single',0.),('single',.2),('single',.8)):
        n=sum(x['kind']==kind and x['k']==k for x in X); a=sum(x['full'] for x in X if x['kind']==kind and x['k']==k); b=sum(g for g,x in zip(got,T) if x['kind']==kind and x['k']==k)
        print('%-6s planted %2.0f%%/yr | before %d/%d = %.1f%% | after %d/%d = %.1f%% [%.1f, %.1f]'%(kind,k*100,a,n,100*a/n,b,n,100*b/n,*[100*v for v in A.w(b,n)]))
