"""Historical earnings dates from Yahoo for every dev or confirm member. Dates only; no estimate is kept. Prints coverage."""
import json,sys,time,warnings,pathlib; warnings.filterwarnings('ignore'); sys.path[:0]=['src','tools']
import logging; logging.getLogger('yfinance').setLevel(logging.CRITICAL)
from signal_breadth import load; from autopoiesis.research import breadth
import numpy as np
phase,R=sys.argv[1],pathlib.Path(sys.argv[2]); out=R/'earnings_dates.json'; have=json.loads(out.read_text()) if out.exists() else {}
p,s,e=load(phase,R); M={t:breadth.eligible(p,t-1) for t in range(s,e,breadth.EVERY)}; names=sorted({p.symbols[c] for m in M.values() for c in m}); print(len(names),'names were members')
import yfinance as yf; err=0
for i,n in enumerate(n for n in names if n not in have):
    for k in range(4):
        try: d=yf.Ticker(n.replace('.','-')).get_earnings_dates(limit=80); have[n]=[] if d is None else sorted({str(x.date()) for x in d.index}); break
        except Exception as x:
            if 'ate limit' in str(x) or 'Too Many' in str(x): time.sleep(30*(k+1)); continue
            have[n]=[]; err+=1; break
    if i%50==0: out.write_text(json.dumps(have)); out.chmod(0o600)
    time.sleep(.4)
out.write_text(json.dumps(have)); out.chmod(0o600)
import datetime as dt; by={}
for t,m in M.items():
    d=p.calendar[t]
    for c in m:
        ok=any(0<(d-dt.date.fromisoformat(x)).days<=100 for x in have.get(p.symbols[c],())); y=by.setdefault(d.year,[0,0]); y[0]+=ok; y[1]+=1
print(phase,'names with no date',sum(not have.get(n) for n in names),'errors',err,'| coverage by year',{y:round(a/b,3) for y,(a,b) in by.items()},'| all %.1f%%'%(100*sum(a for a,_ in by.values())/sum(b for _,b in by.values())))
