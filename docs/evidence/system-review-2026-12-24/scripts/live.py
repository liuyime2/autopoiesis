import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Read-only: per-strategy fills from the live journal, dumped to a compact private file."""
import sys, json, pickle
from pathlib import Path
from collections import Counter, defaultdict
sys.path.insert(0,'src')
from autopoiesis.journal import JsonlJournal
from autopoiesis.fill_reconciler import confirmed_fill_events
from autopoiesis.equity_curve import daily_marks
J=Path(RT+'journal.jsonl')
j=JsonlJournal(J); recs=j.read_all(); evs=j.read_events()
print(len(recs),'cycles',len(evs),'events')
fills=[]
for e in confirmed_fill_events(evs):
    p=e.payload; fills.append((e.timestamp,e.strategy_id,p.get('symbol'),str(p.get('side') or p.get('action')),p))
print(Counter(f[1] for f in fills).most_common(12)); print(fills[-1])
marks=daily_marks(recs)
print(marks[0],marks[-1],len(marks))
dec=[]
for r in recs:
    d=r.decision; s=r.snapshot
    dec.append(dict(ts=s.timestamp,sym=s.symbol,px=s.last_price,act=getattr(d.action,'value',str(d.action)),src=getattr(d,'decision_source',None) or getattr(d,'source',None),strat=d.strategy_id if hasattr(d,'strategy_id') else None,rule=getattr(d,'rule_action',None),ovr=getattr(d,'override_reason',None),exe=getattr(r.execution.status,'value',str(r.execution.status)) if r.execution else None,lat=getattr(r,'timing',None),eq=getattr(s,'account_equity',None)))
pickle.dump(dict(fills=fills,marks=marks,dec=dec),open(sys.argv[1],'wb'))
print(dec[-1]); print(Counter(e.event_type for e in evs).most_common(40))
