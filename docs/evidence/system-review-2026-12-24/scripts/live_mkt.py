"""Does the live target builder compute the registered v7 score? Real bars, one date, names only; no return is reported."""
import sys,json,time; from pathlib import Path; from datetime import date
W=Path('.'); sys.path[:0]=[str(W/'src'),str(W/'tools')]
from concurrent.futures import ProcessPoolExecutor
from autopoiesis.replay import load_bars; from autopoiesis.research import xsection; from autopoiesis.research.gate_calibration import universe_panel; from autopoiesis.research.universe import members_at
import basket_targets as bt
F=Path('runtime/autopoiesis/replay/universe-forward-1Day-adjall'); CUT=date(2025,6,1)
def ld(s): b=load_bars(F/f'{s}.json'); return s,[x for x in b if x.timestamp.date()>=CUT] if b else []
if __name__=='__main__':
    t0=time.time(); syms=json.loads((F/'manifest.json').read_text())['symbols']
    with ProcessPoolExecutor(24) as p: bars={s:b for s,b in p.map(ld,syms,chunksize=64) if b}
    print(len(bars),'symbols %.0fs'%(time.time()-t0),flush=True); D=date(2026,12,21)
    m,live=bt.select_targets(bars,D,strategy_id=bt.V7_BASKET_STRATEGY_ID)
    cal=sorted({b.timestamp.date() for s in ('AAPL','MSFT','NVDA','SPY') for b in bars.get(s,[]) if b.timestamp.date()<D}); mk=xsection._market_series
    pts=cal[::-1][:290:5]; mem={d:members_at(d,bars,top_n=500) for d in pts}; print('members built %.0fs'%(time.time()-t0),flush=True)
    panel=universe_panel(bars,{**mem,cal[-1]:m},cutoff=D); t=len(panel['calendar']); need,sc=xsection._ranked_scorer('MOM_IDIOMOM_IDIOREV1_5',panel); r=sc(t,[s for s in m if panel['first'][s]<=t-need]); reg=r[:50]
    p1=universe_panel(bars,{cal[-1]:m},cutoff=D); print('live path: sessions with a nonzero market return',sum(x!=0 for x in mk(p1)[-252:]),'of 252; registered form',sum(x!=0 for x in mk(panel)[-252:]))
    print('top 50 in common, no buffer:',len(set(live)&set(reg))); f=json.load(open('runtime/autopoiesis/basket/targets-2026-12-21.json')) if Path('runtime/autopoiesis/basket/targets-2026-12-21.json').exists() else None
    if f: print('actual 2026-12-21 file: in live-path top 75',len(set(f['symbols'])&set(xsection._ranked_scorer('MOM_IDIOMOM_IDIOREV1_5',p1)[1](t,[s for s in m if p1['first'][s]<=t-need])[:75])),'in registered top 75',len(set(f['symbols'])&set(r[:75])),'of',len(f['symbols']))
