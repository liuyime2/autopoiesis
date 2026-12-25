import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Does the model's veto pick the bad trades, or just say no while the market falls?"""
import pickle,numpy as np,bisect; from collections import defaultdict,Counter; S=LAB
D=sorted(pickle.load(open(S+'/live.pkl','rb'))['dec'],key=lambda x:x['ts']); px=defaultdict(list)
for x in D: px[x['sym']].append((x['ts'].timestamp(),x['px']))
def fwd(s,t,h=86400):
    a=px[s]; i=bisect.bisect_left(a,(t+h,0)); 
    return None if i>=len(a) or a[i][0]>t+h+3.5*86400 else a[i][1]
rows=[]
for x in D:
    if x['src']!='llm' or x['rule'] not in('BUY','SELL'): continue
    t=x['ts'].timestamp(); q=fwd(x['sym'],t); m0=fwd('SPY',t,0); m1=fwd('SPY',t)
    if None in(q,m0,m1): continue
    r=q/x['px']-1; rows.append((x['ts'].date(),x['sym'],x['rule'],x['act'],r*1e4,(m1/m0-1)*1e4,x['ovr'] is not None))
print(len(rows),Counter((r[2],r[3],r[6]) for r in rows))
for rule in('BUY','SELL'):
    for act in('BUY','SELL','HOLD'):
        a=[r for r in rows if r[2]==rule and r[3]==act]
        if len(a)>20: print(f'rule {rule} -> model {act}: n={len(a)} days={len({r[0] for r in a})} next-24h return {np.mean([r[4] for r in a]):+.1f} bps, SPY at the same times {np.mean([r[5] for r in a]):+.1f} bps')
g=defaultdict(lambda:defaultdict(list))
for d,s,rule,act,r,m,o in rows:
    if rule=='BUY': g[(d,s)]['keep' if act=='BUY' else 'veto'].append(r)
diff=[(k,np.mean(v['keep'])-np.mean(v['veto'])) for k,v in g.items() if v['keep'] and v['veto']]; x=np.array([q for _,q in diff]); byd=defaultdict(list)
for (d,_),q in diff: byd[d].append(q)
z=np.array([np.mean(v) for v in byd.values()]); print('same symbol, same day, kept minus vetoed: %+.1f bps over %d symbol-days on %d days, t=%.2f'%(x.mean(),len(x),len(z),z.mean()/z.std(ddof=1)*len(z)**.5))
