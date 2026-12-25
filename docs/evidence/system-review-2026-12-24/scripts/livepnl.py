import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
import pickle,sys,json,datetime as dt
from collections import defaultdict
sys.path.insert(0,'src')
d=pickle.load(open(sys.argv[1],'rb'))
F=RT+'replay/universe-forward-1Day-adjall/'
fl=sorted(d['fills'],key=lambda x:x[0]); B=[f for f in fl if f[1] in('v6-mom-top10','v7-multifactor-top10')]
def closes(s):
    return {b['t'][:10]:b['c'] for b in json.load(open(F+s+'.json'))['bars'] if b['t'][:10]>='2026-11-20'}
import os
C={s:(closes(s) if os.path.exists(F+s+'.json') else {}) for s in {f[2] for f in B}|{'SPY','RSP','MTUM','QQQ'}}
last={}
for x in d['dec']: last[(x['sym'],x['ts'].date().isoformat())]=x['px']
days=sorted({x['ts'].date().isoformat() for x in d['dec'] if x['ts'].date().isoformat()>='2026-11-24'}|{f[0].date().isoformat() for f in B})
pos=defaultdict(float); cash=0; pnl_sym=defaultdict(float); prev=0; out=[]; traded=0
lots=defaultdict(float)
for day in days:
    for t,st,s,side,p in B:
        if t.date().isoformat()!=day: continue
        q=float(p['filled_quantity'])*(1 if side=='BUY' else -1); px=float(p['filled_avg_price'])
        pos[s]+=q; cash-=q*px; pnl_sym[s]-=q*px; traded+=abs(q*px)
    mv=0; miss=0
    for s,q in pos.items():
        if abs(q)<1e-9: continue
        px=C[s].get(day) or last.get((s,day))
        if px is None: c=[v for k,v in sorted(C[s].items()) if k<=day]; l=[v for (a,k),v in sorted(last.items(),key=lambda z:z[0][1]) if a==s and k<=day]; px=(l or c)[-1]; miss+=1
        mv+=q*px
    out.append((day,round(cash+mv,2),round(mv),miss,C['SPY'].get(day) or last.get(('SPY',day))))
    fin={s:(q,(C[s].get(day) or last.get((s,day)))) for s,q in pos.items() if abs(q)>1e-9}
for o in out: print(*o)
for s,(q,px) in fin.items():
    pnl_sym[s]+=q*(px if px else [v for k,v in sorted(C[s].items())][-1])
r=sorted(pnl_sym.items(),key=lambda x:-x[1]); print('traded',round(traded),'open',len(fin)); print('top',[(s,round(v)) for s,v in r[:12]]); print('bottom',[(s,round(v)) for s,v in r[-12:]]); print('sum',round(sum(v for _,v in r)),'negpos',[(s,q) for s,(q,_) in fin.items() if q<0])
