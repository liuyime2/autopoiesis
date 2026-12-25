"""proposer_spec.md, step 1: write and register both arms. Reads no price."""
import sys,json,random,pathlib,urllib.request; sys.path[:0]=['src']
from autopoiesis.research import breadth,prereg
D=pathlib.Path('docs/evidence/system-review-2026-12-24/proposals'); D.mkdir(exist_ok=True); REG=pathlib.Path(sys.argv[1])
key=lambda s:json.dumps(s,sort_keys=True)
PROMPT='''You design trading signals for the 500 largest US stocks. A signal ranks every stock; those with a high score are expected to beat those with a low score over the next one to twelve weeks. Market and sector-like common risk is removed before judging, so only stock-specific effects count.

Fields:
%s

Windows, in trading days: %s. sign is 1 (high values are good) or -1 (high values are bad).
combine is "sum" (one to three terms) or "product" (exactly two terms, an interaction).

Already proposed, do not repeat:
%s

Propose ONE new signal you believe works, for an economic reason. Answer with JSON only:
{"reason": "<why>", "combine": "<sum or product>", "terms": [{"field": "<field>", "window": <one of the windows>, "sign": <1 or -1>}, ...]}'''
def ask(seen,seed):
    q=PROMPT%('\n'.join('- %s: %s'%(k,v[1]) for k,v in breadth.FIELDS.items()),list(breadth.WINDOWS),'\n'.join(seen) or '(none)')
    b=json.dumps({'model':'gemma4:e4b','stream':False,'think':False,'format':'json','options':{'temperature':.8,'seed':seed,'num_ctx':8192},'messages':[{'role':'user','content':q}]}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:11434/api/chat',b,{'Content-Type':'application/json'}),timeout=300).read())['message']['content']
def draw(rng,n,how):
    while True:
        t=[{'field':rng.choice(list(breadth.FIELDS)),'window':rng.choice(breadth.WINDOWS),'sign':rng.choice((1,-1))} for _ in range(n)]
        try: return breadth.parse_signal({'combine':how,'terms':t})
        except ValueError: pass
M=[];bad=0;log=[]
for seed in range(200):
    if len(M)==10: break
    text=ask([key(s) for s in M],seed); log.append(text)
    try: d=json.loads(text); s=breadth.parse_signal({k:d[k] for k in ('combine','terms')})
    except Exception: bad+=1; continue
    if key(s) in {key(x) for x in M}: bad+=1; continue
    M.append(s)
rng=random.Random(20261225); X=[]
for m in M:
    while True:
        s=draw(rng,len(m['terms']),m['combine'])
        if key(s) not in {key(x) for x in M+X}: X.append(s); break
Y=[draw(rng,len(M[i%10]['terms']),M[i%10]['combine']) for i in range(300)]
for arm,L in (('model',M),('random',X)):
    for i,s in enumerate(L,1):
        f=D/f'{arm}-{i:02d}.spec'; f.write_text(f'''# {arm} arm of proposer_spec.md
hypothesis: members with a high score beat members with a low score, with common risk removed
family: proposer-{arm}
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
primary_metric: mean daily market-adjusted return of the neutral weights, per dollar of gross exposure
expected_trades: 214
trials_in_family: 10
events: earnings_dates.json
signal: {key(s)}
rule: tools/signal_breadth.py at 5%/10 one-sided on dev; a pass may confirm once on 2017-01-03..2021-07-30
ledger_ref: none
'''); prereg.register(f,REG)
(D/'yardstick.json').write_text('\n'.join(key(s) for s in Y)+'\n'); (D/'model_answers.jsonl').write_text('\n'.join(json.dumps(t) for t in log)+'\n')
print('model calls',len(log),'invalid or repeated',bad)
for s in M: print('model ',s['combine'],[(t['field'],t['window'],t['sign']) for t in s['terms']])
for s in X: print('random',s['combine'],[(t['field'],t['window'],t['sign']) for t in s['terms']])
