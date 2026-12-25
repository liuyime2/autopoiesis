import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Ken French daily portfolios (CRSP, survivorship-free). Value-weighted, gross of cost."""
import numpy as np, pandas as pd, re
D=LAB+'/ff/'
def rd(f):
    L=open(D+f,encoding='latin1').read().split('\n'); i=next(k for k,l in enumerate(L) if l.startswith(',')); rows=[]
    for l in L[i+1:]:
        if not re.match(r'\s*\d{8}',l): break
        rows.append([x.strip() for x in l.split(',')])
    d=pd.DataFrame(rows,columns=['d']+[c.strip() for c in L[i].split(',')[1:]]).set_index('d').astype(float); d.index=pd.to_datetime(d.index); return d.where(d>-99)/100
ff=rd('F-F_Research_Data_Factors_daily.csv'); rf=ff['RF']; mkt=ff['Mkt-RF']+rf
m25=rd('25_Portfolios_ME_Prior_12_2_Daily.csv'); r25=rd('25_Portfolios_ME_Prior_1_0_Daily.csv'); d10=rd('10_Portfolios_Prior_12_2_Daily.csv')
op=rd('25_Portfolios_ME_OP_5x5_Daily.csv')
def st(x,b=mkt):
    i=x.dropna().index.intersection(b.dropna().index); x=x[i];b=b[i];r=rf[i]; y=x-r;m=b-r; be=np.cov(y,m)[0,1]/m.var(); a=y-be*m; n=len(i)
    eq=(1+x).cumprod(); yrs=n/252
    return dict(cagr=eq.iloc[-1]**(1/yrs)-1,Sh=y.mean()/y.std()*252**.5,DD=(eq/eq.cummax()-1).min(),ex=(x-b).mean()*252,TE=(x-b).std()*252**.5,beta=be,alpha=a.mean()*252,t_alpha=a.mean()/a.std()*n**.5)
if __name__=='__main__':
    print(m25.columns[20:].tolist(),r25.columns[20:].tolist(),op.columns[20:].tolist())
    P={'market':mkt,'big mom Q5':m25.iloc[:,24],'mom D10 (VW)':d10.iloc[:,9],'big rev Q1':r25.iloc[:,20],'big rev Q5(st winners)':r25.iloc[:,24],'big OP Q5':op.iloc[:,24]}
    P['mom+rev 50/50']=.5*P['big mom Q5']+.5*P['big rev Q1']; P['mom+OP 50/50']=.5*P['big mom Q5']+.5*P['big OP Q5']
    for a,b in(('1963-07','2026-10'),('1963-07','1999-12'),('2000-01','2020-06'),('2010-01','2020-06'),('2020-07','2026-10')):
        print('==',a,b); 
        for k,x in P.items():
            s=st(x[a:b]); print(k.ljust(24),' '.join(f'{q}={v:+.2f}' if q in('Sh','beta','t_alpha') else f'{q}={v:+6.1%}' for q,v in s.items()))
