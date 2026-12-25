import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Which claims can a forward paper test settle, and when? Uses DEV daily differences; 80% power, one-sided 5%."""
from v8 import *; from e10 import ARM
def yrs(mu,sd,z=1.645+.842): return (z*sd/mu)**2/252
xs={}
for n in ('v7','r4b3'):
    for c in (0,8): xs[n,c]=v8(facs=ARM[n][0],buf=ARM[n][1],target=None,cost=c*1e-4)
for c in (0,8): d=xs['r4b3',c][0]-xs['v7',c][0]; print('low-turnover minus v7, %d bps: mean %+.1f%%/yr TE %.1f%%'%(c,d.mean()*25200,d.std()*252**.5*100),'years by return difference %.1f'%yrs(abs(d.mean()),d.std()))
a=(xs['v7',0][0]-xs['v7',8][0]); b=(xs['r4b3',0][0]-xs['r4b3',8][0]); s=a-b; w=s.groupby(np.arange(len(s))//5).sum()
print('cost paid: v7 %.2f%%/yr, low-turnover %.2f%%/yr; weekly saving mean %.2f bps sd %.2f bps -> %.0f weeks to show the saving > 0'%(a.mean()*25200,b.mean()*25200,w.mean()*1e4,w.std()*1e4,((1.645+.842)*w.std()/w.mean())**2))
A=lambda x:(x-r)-np.cov(x-r,M-r)[0,1]/(M-r).var()*(M-r)
for n in ('v7','r4b3'):
    y=A(xs[n,8][0]); 
    for f in (1,.5,.25): print(n,'alpha at %d%% of DEV size (%.1f%%/yr): %.1f years to confirm'%(f*100,y.mean()*25200*f,yrs(y.mean()*f,y.std())))
