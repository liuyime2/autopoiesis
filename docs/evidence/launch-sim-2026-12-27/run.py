import sys, json, contextlib, shutil, traceback, os, datetime as _dt
from collections import Counter
from world import *
import autopoiesis.cli
patch()
V7=set(json.load(open(RUNTIME/'basket/targets-2026-12-28.json.superseded'))['symbols'])|{p['symbol'] for p in M['positions']}-{'TLT','BIL','SPY','SGOV','VTI','ITOT'}
def summary(b,label):
    v=lambda a:round(b.pos.get(a,0)*b.px(a)); left=[a for a in b.pos if a in V7 and a not in('VTI','ITOT','SPY','TLT','BIL','SGOV')]
    return dict(at=label,v7_left=len(left),left=left[:6],VTI=v('VTI'),ITOT=v('ITOT'),SPY=v('SPY'),bills=v('BIL')+v('SGOV'),cash=round(b.cash),orders=len(b.orders),day_loss=round(b.last_equity-b.equity()))
def go(name,opts=None,engine=None,begin=T(MON,9,0),until=T(TUE,10,35),prep=None,events=None,maint=150,real=False,lib=False,restart_on_death=30):
    """events: list of (time, 'stop'|'kill') -> the daemon ends then and a new one is started 30 s later, as systemd does."""
    V.now=begin; V.mono=0; V.end=until; V.hooks=[]; o=dict(opts or {}); b=Broker(**o); d=workdir(real,lib); e=engine or Engine()
    if prep: prep(d,b)
    marks=[]; todo=[(T(MON,10,30),'Mon 10:30'),(T(MON,16,0),'Mon close'),(T(TUE,10,30),'Tue 10:30'),(T(TUE,16,0),'Tue close'),(T(WED,10,30),'Wed 10:30'),(T((2026,12,31),10,30),'Thu 10:30'),(T((2027,1,4),10,30),'Jan 4 10:30'),(T((2027,1,8),10,30),'Jan 8 10:30'),(T((2027,1,12),10,30),'Jan 12 10:30')]
    def mark():
        while todo and V.now>=todo[0][0]: marks.append(summary(b,todo.pop(0)[1]))
    V.hooks.append(mark); starts=0; err=[]; rc=[]
    evs=list(events or [])
    while V.now<until and starts<400:
        starts+=1
        try:
            dm=start(d,b,e,maint)
            nxt=evs[0] if evs else None
            if nxt:
                def h(nxt=nxt,dm=dm):
                    if V.now>=nxt[0] and evs and evs[0] is nxt:
                        evs.pop(0)
                        if nxt[1]=='kill': raise Killed()
                        dm._stop_requested=True
                V.hooks.append(h)
            r=dm.run(); rc.append(r)
        except Killed: rc.append('killed'); pathlib_unlink(d/'daemon.pid')
        except Exception as x: err.append(f'{type(x).__name__}: {x}'[:200]); rc.append('exc'); pathlib_unlink(d/'daemon.pid')
        finally: V.hooks[:]=[mark]
        ec=getattr(dm,'error_count',None); le=getattr(dm,'_last_error',None)
        if V.now<until: V.tick(30 if starts<5 else 600)   # systemd restarts after 30 s, then the start limit; the watchdog retries every 10 min
    from autopoiesis.journal import JsonlJournal
    j=JsonlJournal(d/'journal.jsonl',lock=False); rec=[r for r in j.read_all(since=begin)] ; ev=j.read_events(since=begin)
    gaps=[(y[0]-x[0]).total_seconds() for x,y in zip(b.beats,b.beats[1:])]
    out=dict(name=name,marks=marks,violations=b.bad[:8],n_viol=len(b.bad),min_cash=round(b.min_cash),starts=starts,rc=dict(Counter(map(str,rc))),err=err[:2],errors=ec,last_error=le,max_beat_gap=round(max(gaps or [0])),
      status=dict(Counter(o.status for o in b.orders)),per_day=dict(Counter(str(o.submitted_at.astimezone(NY).date()) for o in b.orders)),
      exec=dict(Counter(r.execution.status for r in rec)),refused=Counter((r.guardian.reason[:60] if not r.guardian.approved else r.execution.message[:46]) for r in rec if r.decision.action!='HOLD' and r.execution.status!='SUBMITTED').most_common(5),
      failed=Counter(x.message[:80] for x in ev if x.status=='FAILED').most_common(3),cycles=len(rec),dir=str(d))
    shutil.rmtree(d,ignore_errors=True) if not os.environ.get('KEEP') else None
    return out
def pathlib_unlink(p):
    try: p.unlink()
    except FileNotFoundError: pass
def show(o):
    print(f"## {o['name']}"); 
    for m in o['marks']: print('  ',m)
    for k in('violations','n_viol','min_cash','starts','rc','err','errors','last_error','max_beat_gap','status','per_day','exec','refused','failed','cycles'):
        if o[k] not in ([],{},None): print(f'   {k}: {o[k]}')
    sys.stdout.flush()
if __name__=='__main__':
    import scen
    names=sys.argv[1:] or list(scen.S)
    for n in names:
        try: o=scen.S[n](); show(o)
        except BaseException: print('## ',n,'HARNESS FAILURE'); traceback.print_exc(file=sys.stdout)
