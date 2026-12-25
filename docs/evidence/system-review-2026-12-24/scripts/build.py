import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Dense OHLCV arrays from the frozen universe cache, strictly before the DEV cutoff."""
import json, sys, os, numpy as np, pickle
from concurrent.futures import ProcessPoolExecutor
U=RT+'replay/universe-1Day-adjall/'
CUT='2025-11-01'
def rd(f):
    d=json.load(open(U+f))
    if 'bars' not in d: print('skip',f); return f,[]
    return d.get('symbol',f[:-5]),[(b['t'][:10],b['o'],b['h'],b['l'],b['c'],b['v']) for b in d['bars'] if b['t'][:10]<CUT]
if __name__=='__main__':
    fs=[f for f in os.listdir(U) if f.endswith('.json') and 'manifest' not in f and 'listed' not in f and 'traded' not in f]
    with ProcessPoolExecutor(16) as p: rows=[r for r in p.map(rd,fs,chunksize=64) if r[1]]
    cal=sorted({b[0] for _,bs in rows for b in bs}); ix={d:i for i,d in enumerate(cal)}
    syms=sorted(s for s,_ in rows); si={s:i for i,s in enumerate(syms)}
    A=np.full((5,len(cal),len(syms)),np.nan,dtype=np.float32)
    for s,bs in rows:
        j=si[s]
        for b in bs: A[:,ix[b[0]],j]=b[1:]
    np.savez(sys.argv[1],A=A,cal=np.array(cal),syms=np.array(syms)); print(A.shape,cal[0],cal[-1])
