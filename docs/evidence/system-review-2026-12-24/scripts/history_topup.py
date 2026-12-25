"""Bring the bars fetched on 2026-12-25 to what the corrected tool fetches: add COMPANY_THEN, drop the two renamed funds."""
import json,pathlib,sys; sys.path[:0]=['src','tools']
from datetime import datetime,timezone
import fetch_universe_history as h; from fetch_replay_bars import client_from_env; from fetch_universe_bars import set_digest
from autopoiesis.replay import ReplayBar,save_bars; from autopoiesis.research.manifest import dataset_fingerprint; from autopoiesis.atomicio import write_json_atomic
R=pathlib.Path(sys.argv[1]); a,z='2016-01-04','2021-07-30'; c=client_from_env(); T=sorted(h.COMPANY_THEN); F={}
for m in h.months(a,z):
    v=h.dollar_volume(c,T,m)
    for s,b in h.daily(c,sorted(v),m,a,z,'all').items(): F[(s,m)]=b
K=h.companies(F)
for kind in ('all','raw'):
    d=R/f'universe-2016-asof-{kind}'; M=json.loads((d/'manifest.json').read_text()); E=M['symbols']
    for s in ('SPLG','CSJ'): E.pop(s,None); (d/f'{s}.json').unlink(missing_ok=True)
    for n,(s,m) in K.items():
        if n in E: n=f'{s}@{m}'
        rows=F[(s,m)] if kind=='all' else h.daily(c,[s],m,a,z,'raw')[s]
        B=[ReplayBar(timestamp=datetime.fromisoformat(b['t'].replace('Z','+00:00')).astimezone(timezone.utc),open=float(b['o']),high=float(b['h']),low=float(b['l']),close=float(b['c']),volume=float(b['v'])) for b in rows]
        f=d/f'{n}.json'; save_bars(f,n,B); f.chmod(0o600); E[n]=dict(bars=len(B),first=rows[0]['t'][:10],last=rows[-1]['t'][:10],ticker=s,as_of=m,fingerprint=dataset_fingerprint(n,B))
    M['set_sha256']=set_digest(E,M['etp_filter']['sources']); M['topped_up']=dict(added=sorted(K),dropped=['CSJ','SPLG']); write_json_atomic(d/'manifest.json',M); (d/'manifest.json').chmod(0o600)
print('added',len(K),{n:E[n if n in E else n]['last'] for n in K if n in E},'set',M['set_sha256'][:16])
