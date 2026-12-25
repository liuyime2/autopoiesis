"""Weekly membership by the raw-price rule, saved where load_universe_panel looks. Prints data quality; reads no return.
`check` compares this code's membership with the registered one on dev first."""
import sys,json,pathlib,datetime as dt; sys.path[:0]=['src','tools']
import numpy as np; from autopoiesis.research import breadth; from fetch_universe_bars import ETP_SOURCES,etp_symbols
R=pathlib.Path(sys.argv[2])
if sys.argv[1]=='check':
    p=breadth.load_panel(R/'universe-1Day-adjall',dt.date(2025,11,1)); M=json.loads(next(R.glob('universe-membership-ac0531645963-2025-11-01-top500-step5.json')).read_text())['members']; ix={d.isoformat():i for i,d in enumerate(p.calendar)}
    o=[len({p.symbols[c] for c in p.members(ix[d])}&set(m))/len(m) for d,m in M.items() if m and d in ix]; print('dates',len(o),'mean overlap with the registered membership %.4f, lowest %.4f'%(np.mean(o),min(o))); sys.exit()
A,B=R/'universe-2016-asof-all',R/'universe-2016-asof-raw'; etp=frozenset(etp_symbols(*[(A/n).read_text(errors='replace') for n in ETP_SOURCES])); end=dt.date(2021,7,31)
p=breadth.load_panel(A,end,raw_cache=B,skip=etp); q=breadth.Panel(p.calendar,p.symbols,p.open,p.high,p.low,p.close,p.volume,price_floor=p.close)
sha=json.loads((A/'manifest.json').read_text())['set_sha256']; mem={}; last=np.array([np.flatnonzero(p.has[:,c]).max() for c in range(len(p.symbols))]); T=len(p.calendar); by={}
for i in range(0,T,breadth.EVERY):
    m=p.members(i)
    if not len(m): continue
    mem[p.calendar[i].isoformat()]=[p.symbols[c] for c in m]; y=by.setdefault(p.calendar[i].year,dict(dates=0,members=0,later_gone=0,missing=0,cells=0,split_bias=0)); y['dates']+=1; y['members']+=len(m); y['later_gone']+=int((last[m]<T-10).sum()); h=p.has[max(0,i-21):i][:,m]; y['missing']+=int((~h).sum()); y['cells']+=h.size; y['split_bias']+=len(set(m)-set(q.members(i)))
f=R/f'universe-membership-{sha[:12]}-{end.isoformat()}-top500-step5.json'; f.write_text(json.dumps(dict(set_sha256=sha,cutoff=end.isoformat(),top_n=500,grid_step=5,price_rule='raw close',members=mem))+'\n'); f.chmod(0o600)
print('symbols',len(p.symbols),'sessions',T,p.calendar[0],p.calendar[-1],'set',sha[:16])
for y,v in sorted(by.items()): print(y,'members %.0f | gone before 2021-07-30 %.1f%% | missing bars %.2f%% | names the adjusted-price rule would wrongly drop %.1f'%(v['members']/v['dates'],100*v['later_gone']/v['members'],100*v['missing']/v['cells'],v['split_bias']/v['dates']))
C=R/'universe-1Day-adjall'; o=breadth.load_panel(C,end); s=[x for x in p.symbols if x in set(o.symbols)]; a={d:i for i,d in enumerate(p.calendar)}; b={d:i for i,d in enumerate(o.calendar)}; D=[d for d in o.calendar[1:] if d in a]
live={x for d,m in mem.items() if d>='2020-08' for x in m}; s=[x for x in s if x in live]; i=[p.symbols.index(x) for x in s]; j=[o.symbols.index(x) for x in s]; u=p.returns[[a[d] for d in D]][:,i]; v=o.returns[[b[d] for d in D]][:,j]; e=np.abs(u-v)
print('overlap 2020-07..2021-07 with the old tape:',len(s),'members,',len(D),'sessions; daily returns differ by more than 0.1%% in %.2f%%, 1%% in %.3f%%, 5%% in %.4f%% of cells; correlation %.4f'%(100*(e>.001).mean(),100*(e>.01).mean(),100*(e>.05).mean(),np.corrcoef(u.ravel(),v.ravel())[0,1]))
