import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
import pickle,json,os,numpy as np; from zoneinfo import ZoneInfo; S=LAB; NY=ZoneInfo('America/New_York')
F=RT+'replay/universe-forward-1Day-adjall/'
d=pickle.load(open(S+'/live.pkl','rb')); D=sorted(d['dec'],key=lambda x:x['ts']); sub=[x for x in D if x['exe']=='SUBMITTED']
rows=[]; when=[]; seen=set()
for t,st,s,side,p in d['fills']:
    if st not in('v6-mom-top10','v7-multifactor-top10') or not p.get('filled_avg_price') or p.get('order_id') in seen: continue
    seen.add(p.get('order_id')); q=float(p['filled_quantity']); px=float(p['filled_avg_price']); sg=1 if side=='BUY' else -1; day=t.astimezone(NY)
    c=[x for x in sub if x['sym']==s and abs((t-x['ts']).total_seconds())<900]; ref=c[-1]['px'] if c else None
    b={y['t'][:10]:y for y in json.load(open(F+s+'.json'))['bars'][-30:]} if os.path.exists(F+s+'.json') else {}; o=b.get(day.date().isoformat())
    rows.append((q*px,sg*(px/ref-1)*1e4 if ref else np.nan,sg*(px/o['o']-1)*1e4 if o else np.nan,sg*(px/o['c']-1)*1e4 if o else np.nan)); when.append(day.hour*60+day.minute)
a=np.array(rows); w=a[:,0]
def s(j): k=~np.isnan(a[:,j]); v=a[k,j]; v=np.clip(v,-1000,1000); return 'n=%d mean %+.1f bps, value-weighted %+.1f, median %+.1f, se %.1f'%(k.sum(),v.mean(),(v*w[k]).sum()/w[k].sum(),np.median(v),v.std()/k.sum()**.5)
print('orders',len(a),'mean ticket $%.0f'%w.mean(),'fill time (min after 9:30) median %d, p90 %d'%(np.median(when)-570,np.percentile(when,90)-570))
print('fill vs decision quote ',s(1)); print('fill vs that day open  ',s(2)); print('fill vs that day close ',s(3))
print('annual cost drag of v7 at 19.7x turnover: 3bps -> %.2f%%, 10 -> %.2f%%, 20 -> %.2f%%'%(.0003*1970,.001*1970,.002*1970))
