"""claims_followup.md: the false-pass rate of the 72-rule search on 500 new no-signal paths. SYNTHETIC."""
from c1 import *
if __name__=='__main__':
    with ProcessPoolExecutor(24,initializer=init) as p: X=list(p.map(search,range(778000,778500),chunksize=4))
    a=sum(x[0] for x in X); print('SYNTHETIC. 72-rule search, no signal: gate passes any %d/500 = %.1f%% [%.1f, %.1f]; ungated accepts any %d/500'%(a,a/5,*[100*v for v in w(a,500)],sum(x[1] for x in X)))
