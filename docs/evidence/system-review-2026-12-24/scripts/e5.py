import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
from sim import *; from lab import cX,rank01; from feat import U
IC=lambda f:None
# placebo: the same construction at the wrong calendar offsets
def ic(fn):
    r=[]
    for t in range(start,T-5):
        e=np.flatnonzero(elig[t]); v=np.nan_to_num(fn(t)[e]); 
        if v.std()==0: r.append(0.); continue
        y=R[t:t+5].sum(0)[e]; r.append(np.corrcoef(v.argsort().argsort(),y.argsort().argsort())[0,1])
    r=np.array(r); m=r[:len(r)//21*21].reshape(-1,21).mean(1); return r.mean(),m.mean()/m.std(ddof=1)*len(m)**.5
print('window of 21 sessions beginning L sessions ago (L=252 is the same month last year)')
for L in (42,63,84,105,126,147,168,189,210,231,252,273,294,315): 
    s0=max(start,L); print(L,'IC %+.4f t=%+.2f'%ic(lambda t:(cX[t-L+21]-cX[t-L])[U] if t>=L else np.zeros(K)),end=' | ')
print(); 
for L in (504,): print(L,'IC %+.4f t=%+.2f'%ic(lambda t:(cX[t-L+21]-cX[t-L])[U] if t>=L+1 else np.zeros(K)))
for w in (5,10,21,42): print('same start, length',w,'IC %+.4f t=%+.2f'%ic(lambda t:(cX[t-252+w]-cX[t-252])[U]))
print('--- portfolios, fill at open'); log('v7',V7W,sim(score(V7W)))
for sw in (.5,1,2): log(f'v7+season x{sw}',{**V7W,'season':sw},sim(score({**V7W,'season':sw})))
log('season only',{'season':1},sim(score({'season':1}))); log('imom+rev+season',{'imom':1,'rev1':.5,'rev5':.5,'season':1},sim(score({'imom':1,'rev1':.5,'rev5':.5,'season':1})))
print('--- live form: one weekly rebalance, all five phases')
for nm,w in (('v7',V7W),('v7+season',{**V7W,'season':1})):
    r=[sim(score(w),tr=1,phase=p) for p in range(5)]; print(nm,'IR by phase',[round(float((x-b).mean()/(x-b).std()*252**.5),2) for b,x,_ in r],'mean ex %+.1f%%'%(np.mean([(x-b).mean() for b,x,_ in r])*25200))
