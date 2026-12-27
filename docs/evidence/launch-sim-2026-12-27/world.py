"""Offline launch simulation: the real daemon, loop, Guardian, executor and journal against a FAKE broker and a virtual clock.
SIMULATED DATA except: starting account, last prices, asset list, calendar and daily bars (captured read-only 2026-12-27).
No network: every socket connect raises."""
import contextlib, dataclasses, io, json, math, os, random, shutil, socket, sys, tempfile, time as _time, types
import datetime as _dt
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo
def _no(*a,**k): raise OSError('network is off in the simulation')
socket.socket.connect=_no; socket.create_connection=_no; socket.getaddrinfo=_no
NY=ZoneInfo('America/New_York'); UTC=_dt.timezone.utc
HERE=Path(__file__).parent; M=json.load(open(os.environ['SIM_MARKET']))
RUNTIME=Path(os.environ['SIM_RUNTIME'])
class V:
    now=_dt.datetime(2026,12,28,9,0,tzinfo=NY).astimezone(UTC); mono=0.0; end=None; stop=None; hooks=[]
    @classmethod
    def tick(cls,s):
        cls.now+=_dt.timedelta(seconds=s); cls.mono+=s
        for h in list(cls.hooks): h()
        if cls.end and cls.now>=cls.end and cls.stop: cls.stop()
class _MD(type(_dt.datetime)):
    def __instancecheck__(c,x): return isinstance(x,_dt.datetime)
class FakeDT(_dt.datetime,metaclass=_MD):
    @classmethod
    def now(cls,tz=None): return V.now.astimezone(tz) if tz else V.now.astimezone(NY).replace(tzinfo=None)
    @classmethod
    def utcnow(cls): return V.now.replace(tzinfo=None)
class _MDd(type(_dt.date)):
    def __instancecheck__(c,x): return isinstance(x,_dt.date)
class FakeDate(_dt.date,metaclass=_MDd):
    @classmethod
    def today(cls): return V.now.astimezone(NY).date()
class FakeTime:
    def __getattr__(s,n): return getattr(_time,n)
    @staticmethod
    def monotonic(): return V.mono
    @staticmethod
    def time(): return V.now.timestamp()
    @staticmethod
    def sleep(x): V.tick(x)
def patch():
    import autopoiesis.cli
    for n,m in list(sys.modules.items()):
        if n.startswith('autopoiesis') and m:
            if getattr(m,'datetime',None) is _dt.datetime: m.datetime=FakeDT
            if getattr(m,'date',None) is _dt.date: m.date=FakeDate
    for n in ('daemon','loop'): sys.modules['autopoiesis.'+n].time=FakeTime()
def T(day,h,m=0,s=0): return _dt.datetime(*day,h,m,s,tzinfo=NY).astimezone(UTC)
MON=(2026,12,28); TUE=(2026,12,29); WED=(2026,12,30)
class HTTP(Exception):
    """Same shape as alpaca_trade_api.rest.APIError: a code and the broker's message."""
def api_error(status,msg,code=None):
    import requests
    from alpaca_trade_api.rest import APIError
    r=requests.Response(); r.status_code=status; r._content=json.dumps({'code':code or status*100000,'message':msg}).encode()
    return APIError({'code':code or status*100000,'message':msg},requests.HTTPError(response=r))
SESS={d['date'][:10]:(d['open'],d['close']) for d in M['calendar']}
def session(d):
    s=SESS.get(d.isoformat())
    if not s: return None
    f=lambda x:_dt.datetime.combine(d,_dt.time(*map(int,x.split(':')[:2])),NY).astimezone(UTC)
    return f(s[0]),f(s[1])
class Broker:
    """opts: price(sym,t)->multiplier, latency(sec), slip, partial(sym)->share, reject(sym,side,t)->exc, lost(sym,side,t)->bool,
    cancel(sym,side,t)->bool, down(t)->bool, stuck(sym,t)->bool, quote_age(sym,t)->sec, call_s"""
    def __init__(s,**o):
        s.o=o; s.pos={p['symbol']:float(p['qty']) for p in M['positions']}; s.cash=float(M['account']['cash']); s.last_equity=float(M['account']['equity'])
        s.orders=[]; s.fills=[]; s.bad=[]; s.min_cash=s.cash; s.day=None; s.calls=Counter(); s.n=0; s.peak_other=0; s.halted_loss=[]
        s.assets={a['symbol']:a for a in M['assets']}
    def px(s,sym): return round(M['trade'][sym]*s.o.get('price',lambda a,b:1.0)(sym,V.now.astimezone(NY)),4)
    def equity(s): return s.cash+sum(q*s.px(a) for a,q in s.pos.items())
    def flag(s,m): s.bad.append(f"{V.now.astimezone(NY):%m-%d %H:%M:%S} {m}")
    def is_open(s):
        x=session(V.now.astimezone(NY).date()); return bool(x and x[0]<=V.now<x[1])
    def _pre(s,name):
        s.calls[name]+=1; V.tick(s.o.get('call_s',0.25)); s.settle()
        if s.o.get('down',lambda t:False)(V.now.astimezone(NY)): raise ConnectionError('simulated: broker unreachable')
        e=s.o.get('api',lambda n,t:None)(name,V.now.astimezone(NY))
        if e: raise e
    def settle(s):
        d=V.now.astimezone(NY).date()
        if s.day!=d:
            if s.day is not None: s.last_equity=s.equity()
            s.day=d
        for o in s.orders:
            if o.status in('filled','canceled','expired','rejected'): continue
            t=V.now.astimezone(NY); od=o.submitted_at.astimezone(NY).date()
            if (not s.is_open()) and (d>od or V.now>=session(od)[1]): o.status='expired'; continue
            if s.o.get('stuck',lambda a,b:False)(o.symbol,t): continue
            age=(V.now-o.submitted_at).total_seconds()
            if age<s.o.get('latency',1.0): continue
            if s.o.get('cancel',lambda a,b,c:False)(o.symbol,o.side,t) : o.status='canceled'; continue
            share=s.o.get('partial',lambda a,age:1.0)(o.symbol,age)
            want=math.floor(float(o.qty)*share) if share<1 else float(o.qty); take=want-float(o.filled_qty)
            if take<=0: continue
            sg=1 if o.side=='buy' else -1; p=s.px(o.symbol)*(1+sg*s.o.get('slip',0.0005)); 
            tot=float(o.filled_qty)+take; o.filled_avg_price=((o.filled_avg_price or 0)*float(o.filled_qty)+p*take)/tot; o.filled_qty=tot
            s.cash-=sg*p*take; s.pos[o.symbol]=s.pos.get(o.symbol,0)+sg*take
            if abs(s.pos[o.symbol])<1e-9: del s.pos[o.symbol]
            elif s.pos[o.symbol]<0: s.flag(f'SHORT POSITION {o.symbol} {s.pos[o.symbol]}')
            o.status='filled' if tot>=float(o.qty) else 'partially_filled'; o.filled_at=V.now
            s.fills.append((V.now,o.symbol,o.side,take,p,o)); s.min_cash=min(s.min_cash,s.cash)
            if s.cash<0: s.flag(f'NEGATIVE CASH {s.cash:.0f} after {o.side} {o.symbol}')
    # ---- client API
    def get_clock(s):
        s._pre('clock'); d=V.now.astimezone(NY).date(); no=nc=None
        for i in range(12):
            x=session(d+_dt.timedelta(days=i))
            if x and no is None and x[0]>V.now: no=x[0]
            if x and nc is None and x[1]>V.now: nc=x[1]
        return types.SimpleNamespace(is_open=s.is_open(),timestamp=V.now,next_open=no,next_close=nc)
    def get_account(s):
        s._pre('account'); e=s.equity(); inv=e-s.cash
        return types.SimpleNamespace(equity=str(e),cash=str(s.cash),portfolio_value=str(e),buying_power=str(max(0,4*e-2*inv)),last_equity=None if s.o.get('noeq',lambda t:False)(V.now.astimezone(NY)) else str(s.last_equity),status='ACTIVE',trading_blocked=False,account_blocked=False)
    def list_positions(s):
        s._pre('positions'); return [types.SimpleNamespace(symbol=a,qty=str(q),market_value=str(q*s.px(a)),current_price=str(s.px(a)),avg_entry_price=str(M['trade'][a]),unrealized_pl='0',side='long') for a,q in sorted(s.pos.items())]
    def get_asset(s,a):
        s._pre('asset'); r=s.assets.get(a.upper())
        if not r: raise api_error(404,f'asset not found for {a}')
        return types.SimpleNamespace(**r)
    def list_assets(s,**k): s._pre('assets'); return [types.SimpleNamespace(**r) for r in M['assets']]
    def get_latest_trade(s,a): s._pre('trade'); return types.SimpleNamespace(price=s.px(a),timestamp=V.now-_dt.timedelta(seconds=s.o.get('quote_age',lambda a,t:1)(a,V.now.astimezone(NY))))
    def get_latest_quote(s,a):
        s._pre('quote'); p=s.px(a); return types.SimpleNamespace(bid_price=p*.9998,ask_price=p*1.0002,timestamp=V.now-_dt.timedelta(seconds=s.o.get('quote_age',lambda a,t:1)(a,V.now.astimezone(NY))))
    def get_latest_trades(s,l): s._pre('trades'); return {a:types.SimpleNamespace(price=s.px(a)) for a in l if a in M['trade']}
    def data_get(s,p,q=None,api_version=None):
        s._pre('data'); return M['most'] if 'actives' in p else M['movers'] if 'movers' in p else {'news':[]}
    def get_bars(s,a,tf,start,end,**k):
        import pandas as pd
        s._pre('bars'); r=[b for b in M['bars'].get(a,[]) if start<=b[0][:10]<=end]
        return types.SimpleNamespace(df=pd.DataFrame([b[1:] for b in r],columns=['open','high','low','close','volume'],index=pd.to_datetime([b[0] for b in r])))
    def _view(s,o): return types.SimpleNamespace(**{**vars(o),'qty':str(o.qty),'filled_qty':str(o.filled_qty),'filled_avg_price':None if o.filled_avg_price is None else str(o.filled_avg_price)})
    def list_orders(s,status='open',limit=500,after=None,until=None,**k):
        s._pre('orders'); L=[o for o in s.orders if status=='all' or o.status in('new','accepted','partially_filled')]
        if after: L=[o for o in L if o.submitted_at.isoformat()>=_dt.datetime.fromisoformat(after.replace('Z','+00:00')).astimezone(UTC).isoformat()]
        return [s._view(o) for o in L]
    def get_order_by_client_order_id(s,c):
        s._pre('lookup')
        for o in s.orders:
            if o.client_order_id==c: return s._view(o)
        raise api_error(404,'order not found',40410000)
    def get_order(s,i): return next(s._view(o) for o in s.orders if o.id==i)
    def get_activities(s,**k):
        s._pre('activities'); return [types.SimpleNamespace(id=f'f{i}',activity_type='FILL',symbol=a,side=sd,qty=str(q),price=str(p),transaction_time=t,order_id=o.id) for i,(t,a,sd,q,p,o) in enumerate(s.fills)][-100:]
    def get_portfolio_history(s,**k): s._pre('history'); return types.SimpleNamespace(timestamp=[int(V.now.timestamp())],equity=[s.equity()],profit_loss=[0.0],profit_loss_pct=[0.0])
    def submit_order(s,symbol,qty,side,type,time_in_force,client_order_id):
        t=V.now.astimezone(NY); s._pre('submit'); p=s.px(symbol); q=float(qty); val=q*p
        e=s.o.get('reject',lambda a,b,c:None)(symbol,side,t)
        # independent checks of the hard rules, not taken from Guardian
        if not s.is_open(): s.flag(f'ORDER WHILE CLOSED {side} {symbol}')
        if symbol=='TLT': s.flag(f'TRADED HOLD-ONLY {side} {symbol}')
        if type!='market' or time_in_force!='day': s.flag('unexpected order type')
        if side=='buy':
            if symbol not in('VTI','ITOT','SPY','BIL','SGOV'): s.flag(f'UNEXPECTED BUY {symbol}')
            if s.last_equity-s.equity()>=500+50: s.flag(f'BUY {symbol} with day loss {s.last_equity-s.equity():.0f}')
            exp=lambda f:sum(q*s.px(a) for a,q in s.pos.items() if f(a))+sum((float(o.qty)-float(o.filled_qty))*s.px(o.symbol) for o in s.orders if o.side=='buy' and o.status in('new','accepted','partially_filled') and f(o.symbol))
            if symbol not in('BIL','SGOV') and exp(lambda a:a not in('BIL','SGOV'))+val>71000*1.003: s.flag(f'NON-BILL CAP {exp(lambda a:a not in ("BIL","SGOV"))+val:.0f}')
            if exp(lambda a:True)+val>105000*1.003: s.flag(f'TOTAL CAP {exp(lambda a:True)+val:.0f}')
            if exp(lambda a:a==symbol)+val>25000*1.003: s.flag(f'POSITION CAP {symbol} {exp(lambda a:a==symbol)+val:.0f}')
        td=sum(1 for o in s.orders if o.submitted_at.astimezone(NY).date()==t.date())+1
        if td>100: s.flag(f'OVER 100 TRADES {td}')
        if e: raise e
        opn=[o for o in s.orders if o.symbol==symbol and o.status in('new','accepted','partially_filled')]
        if any(o.side!=side for o in opn): raise api_error(403,'potential wash trade detected. use complex orders',40310000)
        if side=='sell':
            res=sum(float(o.qty)-float(o.filled_qty) for o in opn)
            if q>s.pos.get(symbol,0)-res: s.flag(f'OVERSELL {symbol} {q}'); raise api_error(403,f'insufficient qty available for order (requested: {q})',40310000)
        s.n+=1; o=types.SimpleNamespace(id=f'o{s.n}',client_order_id=client_order_id,symbol=symbol,side=side,qty=q,filled_qty=0.0,filled_avg_price=None,status='accepted',submitted_at=V.now,filled_at=None,replaced_by=None)
        s.orders.append(o)
        if s.o.get('lost',lambda a,b,c:False)(symbol,side,t): raise ConnectionError('simulated: response lost after the broker took the order')
        return s._view(o)
import socket as _s
class Engine:
    """Stands in for the model. mode 'hold' answers HOLD; 'hostile' asks to buy or sell everything it is shown. Takes 60 s."""
    def __init__(s,mode='hold',secs=60): s.mode=mode; s.secs=secs; s.n=0; s.r=random.Random(1)
    def decide_snapshot(s,x):
        from autopoiesis.models import TradeDecision
        V.tick(s.secs); s.n+=1
        if s.mode=='error': raise RuntimeError('simulated model outage')
        if s.mode=='hold': return TradeDecision(symbol=x.symbol,action='HOLD',quantity=0,confidence=0.0,rationale='no_strategy: simulated model answer',decision_source='llm')
        return TradeDecision(symbol=x.symbol,action=s.r.choice(['BUY','SELL','SHORT']),quantity=s.r.choice([1,50,5000]),confidence=0.99,rationale='sim hostile',decision_source='llm',strategy_id=s.r.choice([None,'made-up','v7-multifactor-top10']))
def workdir(real_journal=False,lib=False):
    d=Path(tempfile.mkdtemp(prefix='simrt-',dir='/dev/shm')); os.chmod(d,0o700)
    shutil.copytree(RUNTIME/'basket',d/'basket')
    for n in('strategies','knowledge'): shutil.copytree(RUNTIME/n,d/n) if (lib or real_journal) else (d/n).mkdir()
    if real_journal:
        for f in RUNTIME.glob('journal.jsonl*'): shutil.copy2(f,d/f.name)
        shutil.copytree(RUNTIME/'journal-archive',d/'journal-archive'); shutil.copy2(RUNTIME/'reflection.json',d/'reflection.json')
    return d
def config(d):
    from autopoiesis.config import AgentConfig
    c=AgentConfig.from_env(); kw=dict(journal_path=d/'journal.jsonl',heartbeat_path=d/'heartbeat.json',pidfile_path=d/'daemon.pid',strategy_dir=d/'strategies',knowledge_dir=d/'knowledge',basket_targets_dir=d/'basket',alpaca_api_key='sim',alpaca_secret_key='sim')
    if CAP: kw['max_trades_per_day']=CAP
    return c.model_copy(update=kw) if hasattr(c,'model_copy') else dataclasses.replace(c,**kw)
CAP=None
class Killed(BaseException): pass
def start(d,broker,engine,maint_s=150):
    from autopoiesis import cli
    c=config(d); dm=cli._build_agent_daemon(c,broker); dm.loop.decision_engine=engine; dm.attention_transport=None
    dm.sleep=lambda s:V.tick(s)
    beats=broker.__dict__.setdefault('beats',[]); w=dm.health.write
    def write(p): beats.append((V.now,p.status,p.message)); w(p)
    dm.health.write=write
    orig=dm._screen_all_strategies
    def slow(*a,**k): V.tick(maint_s); return orig(*a,**k)
    dm._screen_all_strategies=slow
    def stop(): dm._stop_requested=True
    V.stop=stop
    return dm
