"""Coverage and correctness of insider_net on DEV. Reads no return."""
import collections, json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0,'tools')
import signal_breadth as tool
from autopoiesis.research import breadth
R=Path(sys.argv[1])
def main():
    panel,start,end=tool.load('dev',R,workers=6)
    raw=json.loads((R/'insiders.json').read_text())
    breadth.attach_insiders(panel,raw)
    have,buy,total=collections.Counter(),collections.Counter(),collections.Counter(); miss=collections.Counter(); vals=collections.Counter()
    for t in range(start,end,breadth.EVERY):
        u=t-breadth.DELAY; cols=breadth.eligible(panel,u); y=panel.calendar[t].year
        x=breadth.FIELDS['insider_net'][0](panel,u,126,cols); ok=np.isfinite(x)
        total[y]+=len(cols); have[y]+=int(ok.sum()); buy[y]+=int((x>-1).sum()); miss.update(panel.symbols[c] for c in cols[~ok]); vals.update(np.round(x[ok],1).tolist())
    T=sum(total.values())
    print('coverage %.1f%%'%(100*sum(have.values())/T),{y:'%.0f%%'%(100*have[y]/total[y]) for y in sorted(total)})
    print('any buyer %.1f%%'%(100*sum(buy.values())/T)); print('values',sorted(vals.items()))
    print('missing',miss.most_common(30))
    # independent recount straight from the raw rows, by calendar date, for random member-weeks
    rng=np.random.default_rng(1); bad=n=0
    weeks=list(range(start,end,breadth.EVERY))
    for _ in range(400):
        t=int(rng.choice(weeks)); u=t-1; cols=breadth.eligible(panel,u); c=int(rng.choice(cols)); s=panel.symbols[c]
        lo,hi=panel.calendar[u-126-1].isoformat(),panel.calendar[u-1].isoformat()
        rows=[r for r in raw.get(s,[]) if lo<r[0]<=hi]   # filed after session u-127, by session u-1
        b={r[1] for r in rows if r[2]>0}; q={r[1] for r in rows if r[2]<0}
        want=(len(b)-len(q))/len(b|q) if rows else np.nan
        got=breadth.FIELDS['insider_net'][0](panel,u,126,np.array([c]))[0]
        n+=1; bad+=not (np.isnan(want) and np.isnan(got) or want==got)
    print('independent recount:',n,'checked,',bad,'different; last session read is before the first return day')
if __name__=='__main__': main()
