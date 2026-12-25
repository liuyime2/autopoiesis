"""The account's market exposure now, by holding, and its measured beta by recent window. REAL journal, read only."""
import os,pathlib
from autopoiesis.journal import JsonlJournal
from autopoiesis.equity_curve import daily_marks,market_model
rec=JsonlJournal(pathlib.Path(os.environ.get('AUTOPOIESIS_RUNTIME','runtime/autopoiesis'))/'journal.jsonl').read_all()
m=[x for x in daily_marks(rec) if x.spy is not None]
for n in (len(m)-1,40,25):
    k=m[-n-1:]; print('last %d returns, %s to %s:'%(n,k[0].day,k[-1].day),market_model([x.equity for x in k],[x.spy for x in k]))
s=max((r.snapshot for r in rec if r.snapshot.source=='alpaca'),key=lambda x:x.timestamp); print('last snapshot',s.timestamp.isoformat(timespec='minutes')); a=s.account; pos=getattr(a,'positions',None) or getattr(s,'positions',None)
v={}
for p in (pos.values() if isinstance(pos,dict) else pos or []):
    k=getattr(p,'symbol','?'); g='bills' if k in('BIL','SGOV') else 'bonds' if k=='TLT' else 'SPY' if k=='SPY' else 'other stocks'; v[g]=v.get(g,0)+float(p.market_value)
print('equity %.0f'%a.equity,{k:'%.0f (%.1f%%)'%(x,x/a.equity*100) for k,x in v.items()},'cash %.0f'%getattr(a,'cash',float('nan')))
