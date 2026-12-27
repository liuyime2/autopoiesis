from run import *
import datetime as _dt
S={}
def sc(f): S[f.__name__]=f; return f
BILL={'BIL','SGOV'}
def mv(gap,close,beta=1.0):
    """stocks gap at the open and drift to `close` by 16:00, then stay; bills never move; TLT moves 0"""
    def f(a,t):
        if a in BILL or a=='TLT': return 1.0
        o,c=[x.astimezone(NY) for x in session(_dt.date(*MON))]
        if t<o: return 1.0
        x=min(1,(t-o).total_seconds()/(c-o).total_seconds()); return 1+beta*(gap+(close-gap)*x)
    return f
between=lambda a,b:(lambda t:a<=t.astimezone(UTC)<b)
names=sorted(V7); X=names[len(names)//2]   # one stock in the middle of the round
def once():
    seen=set()
    def f(k):
        if k in seen: return False
        seen.add(k); return True
    return f
@sc
def full_two_days(): return go('calm Monday and Tuesday, real strategy library',until=T(TUE,16,5),lib=True)
@sc
def slow_fills(): return go('every order takes 5 minutes to fill',dict(latency=300),until=T(WED,10,35))
@sc
def very_slow_fills(): return go('every order takes 25 minutes to fill',dict(latency=1500),until=T((2026,12,31),10,35))
@sc
def partial_fills(): return go('half fills at once, the rest after 20 minutes',dict(partial=lambda a,age:.5 if age<1200 else 1.0),until=T(WED,10,35))
@sc
def partial_forever(): return go('orders only ever fill 60%',dict(partial=lambda a,age:.6))
@sc
def slip50(): return go('fills 0.5% worse than the last price',dict(slip=.005))
@sc
def gap_down3(): return go('opens 3% down (about $1,200 day loss)',dict(price=mv(-.03,-.03)))
@sc
def gap_down1(): return go('opens 1% down, closes 2% down',dict(price=mv(-.01,-.02)))
@sc
def crash7(): return go('opens 5% down, closes 12% down',dict(price=mv(-.05,-.12)))
@sc
def up4(): return go('opens 4% up, closes 6% up',dict(price=mv(.04,.06)))
@sc
def loss_mid_switch():
    c=T(MON,9,32,30); return go('market drops 3% after about half of the sales',dict(price=lambda a,t:1.0 if a in BILL or a=='TLT' or t.astimezone(UTC)<c else .97))
@sc
def stock_halted(): return go(f'one stock ({X}) halted all Monday',dict(stuck=lambda a,t:a==X and t.day==28,quote_age=lambda a,t:4000 if a==X and t.day==28 else 1))
@sc
def stock_halted_fresh_quote(): return go(f'one stock ({X}) accepts the order but does not trade on Monday',dict(stuck=lambda a,t:a==X and t.day==28))
@sc
def vti_stale(): return go('VTI quote is 20 minutes old until 11:00',dict(quote_age=lambda a,t:1200 if a=='VTI' and t.hour<11 and t.day==28 else 1))
@sc
def reject_one_sell():
    return go(f'the broker refuses the {X} sale (403) all day',dict(reject=lambda a,b,t:api_error(403,'simulated: asset is not tradable') if a==X else None))
@sc
def reject_first_order_once():
    o=once(); return go('the broker refuses the first order once (422), then accepts',dict(reject=lambda a,b,t:api_error(422,'simulated rejection') if o('x') else None))
@sc
def reject_vti():
    return go('the broker refuses the VTI purchase (403) on Monday only',dict(reject=lambda a,b,t:api_error(403,'simulated: insufficient buying power') if a=='VTI' and t.day==28 else None))
@sc
def rate_limit_submit():
    o=once(); return go('one order answered with 429 rate limit',dict(reject=lambda a,b,t:api_error(429,'too many requests') if a==X and o('x') else None))
@sc
def lost_response():
    o=once(); return go('one order is taken but the answer is lost',dict(lost=lambda a,b,t:a==X and o('x')))
@sc
def never_arrived():
    o=once(); return go('one order times out and never reaches the broker',dict(reject=lambda a,b,t:ConnectionError('simulated timeout') if a==X and o('x') else None))
@sc
def never_arrived_then_restart():
    o=once(); return go('one order never arrives, then the daemon restarts at 11:00',dict(reject=lambda a,b,t:ConnectionError('simulated timeout') if a==X and o('x') else None),events=[(T(MON,11),'stop')])
@sc
def broker_cancels():
    o=once(); return go('the broker cancels the VTI purchase once',dict(cancel=lambda a,b,t:a=='VTI' and o('x')))
@sc
def broker_down_open(): return go('broker unreachable 09:25-10:05',dict(down=between(T(MON,9,25),T(MON,10,5))))
@sc
def broker_down_mid(): return go('broker unreachable 09:32-09:50, in the middle of the sales',dict(down=between(T(MON,9,32),T(MON,9,50))))
@sc
def broker_down_day(): return go('broker unreachable all Monday',dict(down=between(T(MON,9,25),T(MON,16,0))))
@sc
def flaky_api():
    r=random.Random(7); return go('5% of all broker reads fail at random',dict(api=lambda n,t:ConnectionError('simulated') if n!='submit' and r.random()<.05 else None))
@sc
def kill_after_accept():
    b=[0]
    def lost(a,s,t):
        if a==X and not b[0]: b[0]=1; raise Killed()
        return False
    return go('process killed after the broker took an order, before the answer was recorded',dict(lost=lost))
@sc
def kill_before_send():
    b=[0]
    def rej(a,s,t):
        if a==X and not b[0]: b[0]=1; raise Killed()
    return go('process killed after recording the intent, before sending',dict(reject=rej))
@sc
def kill_mid(): return go('process killed twice while switching',events=[(T(MON,9,32,10),'kill'),(T(MON,9,36),'kill')])
@sc
def restart_mid(): return go('orderly restarts at 09:33, 10:20 and 13:00',events=[(T(MON,9,33),'stop'),(T(MON,10,20),'stop'),(T(MON,13),'stop')])
@sc
def late_start(): return go('daemon only comes up at 11:48',begin=T(MON,11,48))
@sc
def start_near_close(): return go('daemon only comes up at 15:57',begin=T(MON,15,57))
@sc
def slow_api_near_close(): return go('comes up at 15:55, every broker call takes 2 s',dict(call_s=2),begin=T(MON,15,55))
@sc
def slow_api(): return go('every broker call takes 3 s',dict(call_s=3))
@sc
def hostile_model(): return go('the model asks to buy, sell or short everything, 5,000 shares',engine=Engine('hostile',20))
@sc
def model_down(): return go('the model fails every time after 240 s',engine=Engine('error',240))
@sc
def slow_maintenance(): return go('each maintenance pass takes 20 minutes',maint=1200)
@sc
def targets_missing(): return go('Monday targets file missing',prep=lambda d,b:(d/'basket/targets-2026-12-28.json').unlink())
@sc
def targets_edited():
    def p(d,b):
        f=d/'basket/targets-2026-12-28.json'; x=json.loads(f.read_text()); x['symbols']=['TSLA','GME']; f.write_text(json.dumps(x))
    return go('Monday targets file edited by hand',prep=p)
@sc
def no_day_start(): 
    return go('broker reports no day-start equity until 11:00',dict(noeq=lambda t:t.hour<11 and t.day==28))
@sc
def early_close():
    SESS['2026-12-28']=('09:30','13:00'); r=go('Monday closes at 13:00'); return r
@sc
def closed_monday():
    del SESS['2026-12-28']; return go('Monday unexpectedly closed')
@sc
def trade_cap():
    def p(d,b):
        b.o['cancel']=lambda a,s,t:t.day==28 and a in V7
    return go('broker cancels every stock sale on Monday; restarts add retries',prep=p,events=[(T(MON,10,10),'stop'),(T(MON,11,10),'stop'),(T(MON,12,10),'stop')],until=T(WED,10,35))
@sc
def real_journal(): return go('calm day on a full copy of the real journal',real=True,until=T(MON,10,35))
# ---- real past days: every stock gaps and moves as it really did on that day (SPY's move where a stock has no bar)
IDX={a:{b[0][:10]:i for i,b in enumerate(v)} for a,v in M['bars'].items()}
def past(day):
    def r(a):
        v=M['bars'].get(a); i=IDX.get(a,{}).get(day)
        if not v or not i: a='SPY'; v=M['bars']['SPY']; i=IDX['SPY'][day]
        return v[i][1]/v[i-1][4], v[i][4]/v[i-1][4]
    R={}
    def f(a,t):
        o,c=[x.astimezone(NY) for x in session(_dt.date(*MON))]
        if t<o: return 1.0
        if a not in R: R[a]=(1.0,1.0) if a in BILL else r(a)
        g,e=R[a]; x=min(1,(t-o).total_seconds()/(c-o).total_seconds()); return g+(e-g)*x
    return f
def _p(day): 
    f=lambda: go(f'Monday moves like the real {day}',dict(price=past(day)))
    f.__name__='past_'+day.replace('-','_'); S[f.__name__]=f
for d in ('2016-06-24','2018-02-05','2020-03-09','2020-03-12','2020-03-13','2020-03-16','2020-03-24','2022-06-13','2024-08-05','2024-12-18','2025-04-03','2025-04-04','2025-04-09'): _p(d)
@sc
def past_sample():
    import random as r; days=[b[0][:10] for b in M['bars']['SPY'][-1500:]]; o=None
    print('days', *(D:=r.Random(3).sample(days,12)))
    for d in D: show(go(f'Monday moves like the real {d}',dict(price=past(d)),until=T(MON,16,5)))
    return go('last sampled day repeated',dict(price=past(D[-1])),until=T(MON,16,5))
def _next(d,b):
    # what the Saturday 2027-01-02 job will write
    from autopoiesis.basket import body_sha256
    x=json.loads((d/'basket/targets-2026-12-28.json').read_text()); x['effective']='2027-01-04'; x['sha256']=body_sha256(x); (d/'basket/targets-2027-01-04.json').write_text(json.dumps(x))
@sc
def two_weeks(): return go('two weeks, new targets file on 2027-01-04',prep=_next,until=T((2027,1,8),10,35))
@sc
def two_weeks_no_job(): return go('two weeks, the Saturday job never writes a new file',until=T((2027,1,12),10,35))
@sc
def loss_then_recover():
    a_,b_=T(MON,9,30),T(MON,11,30); return go('down 3% until 11:30, then back to flat',dict(price=lambda a,t:.97 if a not in BILL and a!='TLT' and a_<=t.astimezone(UTC)<b_ else 1.0),until=T(WED,10,35))
@sc
def refuse_all_monday(): return go('the broker refuses every order on Monday (403)',dict(reject=lambda a,b,t:api_error(403,'simulated') if t.day==28 else None))
@sc
def refuse_10pct():
    r=random.Random(5); return go('the broker refuses 10% of orders at random (422)',dict(reject=lambda a,b,t:api_error(422,'simulated') if r.random()<.1 else None))
@sc
def timeouts_10pct():
    r=random.Random(6); return go('10% of orders time out, half of those reached the broker',dict(reject=lambda a,b,t:ConnectionError('simulated') if r.random()<.05 else None,lost=lambda a,b,t:r.random()<.05),until=T(WED,10,35))
@sc
def funds_cancelled_monday(): return go('both fund purchases cancelled all Monday',dict(cancel=lambda a,b,t:a in('VTI','ITOT') and t.day==28),until=T(WED,10,35))
@sc
def cap_40():
    import world; world.CAP=40
    return go('daily order limit lowered to 40 for this test: reached on Monday, new day Tuesday')
