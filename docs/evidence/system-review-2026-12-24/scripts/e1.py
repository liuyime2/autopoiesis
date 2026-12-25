import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
from lab import *
print(T,N,len(grid),mem.sum(1)[[0,-1]],cal[start],T-start)
b,x,to,h=run(V7); print('bench  ret %+.2f%% sharpe %.2f'%(b.mean()*25200,b.mean()/b.std()*252**.5)); print('v7 parity     ',summ(b,x,to))
print('v7 fill@open  ',summ(*run(V7,fill='open')[:3]))
print('v7 lag 1 day  ',summ(*run(V7,lag=1)[:3]))
print('v7 lag 2 days ',summ(*run(V7,lag=2)[:3]))
for c in (6e-4,1e-3,2e-3): print('v7 open cost %g'%c,summ(*run(V7,fill='open',cost=c)[:3]))
print('--ablation (fill open)')
for k in V7: print(' without',k.ljust(5),summ(*run({a:w for a,w in V7.items() if a!=k},fill='open')[:3]))
print(' without rev  ',summ(*run({'mom':1,'imom':1},fill='open')[:3])); print(' only rev     ',summ(*run({'rev1':.5,'rev5':.5},fill='open')[:3]))
for k in F: print(' only',k.ljust(8),summ(*run({k:1},fill='open')[:3]))
print(' v7 no buffer ',summ(*run(V7,fill='open',buf=1)[:3])); print(' v7 1 tranche/wk',summ(*run(V7,fill='open',tr=1,hold=5)[:3]))
w=h[-1]; top=np.bincount(np.concatenate([np.flatnonzero(q) for q in h]),minlength=N); o=np.argsort(-top)[:40]; print([(syms[i],int(top[i])) for i in o])
