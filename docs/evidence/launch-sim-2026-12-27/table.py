import json,re,sys,ast
from pathlib import Path
H=Path(__file__).parent
def read(p):
    out=[];cur=None
    for l in p.read_text().splitlines():
        if l.startswith('## '): cur={'name':l[3:],'marks':[]}; out.append(cur)
        elif cur is None: continue
        elif l.strip().startswith("{'at'"): cur['marks'].append(ast.literal_eval(l.strip()))
        elif (m:=re.match(r'   (\w+): (.*)',l)): cur[m[1]]=m[2]
    return out
def f(m): return f"{m['v7_left']:>2} {m['VTI']/1000:4.1f} {m['ITOT']/1000:4.1f} {m['bills']/1000:4.1f} {m['cash']/1000:5.1f}" if m else '-'*24
for sub in sys.argv[1:]:
    print(f"{sub:34s} | Monday close: left VTI ITOT bills cash | last mark | viol mincash starts")
    for p in sorted((H/sub).glob('*.txt')):
        R=read(p)
        if not R: print(f'{p.stem:34s} | NO RESULT'); continue
        for r in R:
            if not r['marks']: print(p.stem,r); continue
            mc=next((m for m in r['marks'] if m['at']=='Mon close'),r['marks'][-1]); last=r['marks'][-1]
            print(f"{p.stem:34s} | {f(mc)} | {last['at'][:3]} {f(last)} | {r.get('n_viol')} {r.get('min_cash')} {r.get('starts')} {r.get('violations','')[:90]} {'ERR '+r['err'][:100] if 'err' in r else ''}")
