import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Breadth test, one composite fixed in advance: equal thirds of BIG high momentum, BIG high profitability, BIG high value (Ken French, value weighted, daily, gross)."""
import zipfile,io,re,numpy as np,pandas as pd; from ff import mkt as FM,rf as FR,st; S=LAB
def rd(f,col):
    z=zipfile.ZipFile(f'{S}/ff/{f}.zip'); t=z.read(z.namelist()[0]).decode('latin1').splitlines(); i=next(k for k,l in enumerate(t) if 'BIG' in l.upper() and l.count(',')>=6); H=[h.strip() for h in t[i].split(',')]; rows=[]
    for l in t[i+1:]:
        p=l.split(',')
        if not re.fullmatch(r'\s*\d{8}\s*',p[0]): break
        rows.append([p[0].strip()]+[float(x) for x in p[1:7]])
    d=pd.DataFrame(rows).set_index(0); d.index=pd.to_datetime(d.index); d.columns=H[1:7]; d=d.where(d>-99)/100; print(f,'->',d.columns[5],d.index[0].date(),d.index[-1].date()); return d.iloc[:,5]
X=pd.DataFrame({'momentum':rd('6_Portfolios_ME_Prior_12_2_Daily',5),'profitability':rd('6_Portfolios_ME_OP_2x3_daily',5),'value':rd('6_Portfolios_2x3_daily',5)}).dropna(); X['composite']=X[['momentum','profitability','value']].mean(axis=1); X['mom+profit']=X[['momentum','profitability']].mean(axis=1)
for a,b in (('1963-07','1999-12'),('2000-01','2020-06'),('2020-07','2026-10')):
    print(a,b)
    for c in X: s=st(X[c][a:b],FM[a:b]); print('  ',c.ljust(14),'CAGR %+.1f%% Sharpe %.2f DD %.0f%% beta %.2f alpha %+.1f%% t %.2f'%(s['cagr']*100,s['Sh'],s['DD']*100,s['beta'],s['alpha']*100,s['t_alpha']))
A=pd.DataFrame({c:(X[c]-FR)-np.cov((X[c]-FR).dropna().loc['2000':],(FM-FR).reindex((X[c]-FR).dropna().loc['2000':].index))[0,1]/(FM-FR).loc['2000':].var()*(FM-FR) for c in ('momentum','profitability','value')}).loc['2000':].dropna(); print('correlation of market-adjusted returns since 2000'); print(A.corr().round(2))
g=np.random.default_rng(20261224); Y={}
for c in ('momentum','profitability','value','composite'):
    s=st(X[c]['2000':],FM['2000':]); y=(X[c]-FR)['2000':].dropna(); m=(FM-FR).reindex(y.index); a=(y-s['beta']*m).values; n=len(a); bs=np.array([a[((g.integers(0,n,n//21+1)[:,None]+np.arange(21))%n).ravel()[:n]].mean() for _ in range(2000)])*252; Y[c]=a
    print('2000-01..2026-10',c.ljust(14),'Sharpe %.2f DD %.0f%% alpha %+.1f%% [%+.1f,%+.1f] t %.2f positive years %d/%d'%(s['Sh'],s['DD']*100,s['alpha']*100,np.quantile(bs,.025)*100,np.quantile(bs,.975)*100,s['t_alpha'],(pd.Series(a,y.index).groupby(y.index.year).sum()>0).sum(),y.index.year.nunique()))
s=st(FM['2000':]); print('market Sharpe %.2f DD %.0f%%'%(s['Sh'],s['DD']*100))
