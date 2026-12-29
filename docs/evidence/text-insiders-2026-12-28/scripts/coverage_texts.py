"""Coverage and correctness of text_same on DEV. Reads no return. Usage: python coverage_texts.py <replay folder>"""
import collections, gzip, json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0,'tools')
import signal_breadth as tool
from autopoiesis.research import breadth, filings
R=Path(sys.argv[1])
def main():
    panel,start,end=tool.load('dev',R,workers=6)
    raw=json.loads((R/'filing-texts.json').read_text()); breadth.attach_filings(panel,raw)
    have,total,miss=collections.Counter(),collections.Counter(),collections.Counter()
    for t in range(start,end,breadth.EVERY):
        u=t-breadth.DELAY; cols=breadth.eligible(panel,u); y=panel.calendar[t].year
        ok=np.isfinite(breadth.FIELDS['text_same'][0](panel,u,252,cols)); total[y]+=len(cols); have[y]+=int(ok.sum()); miss.update(panel.symbols[c] for c in cols[~ok])
    print('coverage %.1f%%'%(100*sum(have.values())/sum(total.values())),{y:'%.0f%%'%(100*have[y]/total[y]) for y in sorted(total)})
    print('missing',len(miss),miss.most_common(40))
    v=np.array([m['text_same'] for rows in raw.values() for _,m in rows]); print('filings scored',len(v),'last day',max(d for rows in raw.values() for d,_ in rows),'quantiles 0/1/10/50/90/99/100 %',np.round(np.quantile(v,[0,.01,.1,.5,.9,.99,1]),4))
    # recount without the code under test: pair by hand from sub.txt, cosine with numpy
    idx=[r for z in sorted((R/'sec-financial-statements').glob('*.zip')) for r in filings.read_index(z) if r['filed']<='2025-10-31']
    idx.sort(key=lambda r:(r['filed'],r['month'],r['adsh'])); by=collections.defaultdict(list)
    for r in idx: by[r['cik'],r['form']].append(r)
    C=lambda a:json.loads(gzip.decompress((R/'sec-filing-words'/(a+'.json.gz')).read_bytes()))
    rng=np.random.default_rng(2); names=sorted(raw); n=bad=0; low=[]
    for _ in range(300):
        s=names[rng.integers(len(names))]; day,m=raw[s][rng.integers(len(raw[s]))]
        cand=[r for r in idx if r['ticker']==s and r['filed']==day]; hits=[]
        for r in cand:
            mon=int(r['month'][:4])*12+int(r['month'][4:]); prev=[q for q in by[r['cik'],r['form']] if (q['filed'],q['month'],q['adsh'])<(r['filed'],r['month'],r['adsh'])]
            for back in (12,11,13):
                p=[q for q in prev if int(q['month'][:4])*12+int(q['month'][4:])==mon-back]
                if p:
                    a,b=C(r['adsh']),C(p[0]['adsh']); w=sorted(set(a)|set(b)); x=np.array([a.get(k,0) for k in w],float); y=np.array([b.get(k,0) for k in w],float)
                    if x.sum() and y.sum(): hits.append(x@y/np.linalg.norm(x)/np.linalg.norm(y))
                    break
        n+=1; bad+=not any(abs(h-m['text_same'])<1e-9 for h in hits)
    print('independent recount:',n,'checked,',bad,'different')
    few=tot=0
    for p in (R/'sec-filing-words').glob('*.json.gz'):
        c=json.loads(gzip.decompress(p.read_bytes())); m=sum(c.values()); tot+=1; few+=m>0 and c.get('the',0)/m<0.03
    print('filings where "the" is under 3% of the words, a sign of markup read as text:',few,'of',tot)
    size=[sum(C(r['adsh']).values()) for r in (idx[i] for i in rng.integers(len(idx),size=4000)) if (R/'sec-filing-words'/(r['adsh']+'.json.gz')).exists()]
    print('words in a filing, quantiles 1/10/50/90:',np.quantile(size,[.01,.1,.5,.9]).astype(int),'under 500:',sum(x<500 for x in size),'of',len(size))
    flat=sorted((m['text_same'],s,d) for s,rows in raw.items() for d,m in rows); print('least alike',[(round(a,3),b,c) for a,b,c in flat[:15]])
if __name__=='__main__': main()
