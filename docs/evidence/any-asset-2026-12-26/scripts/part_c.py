"""addendum.md. REAL prices to 2025-10-31."""
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): from part_a import *
import yfinance as yf
print('=== checks of E5'); mk=ff.mkt; fr=ff.rf
def run(look=252,skip=21,k=10,cost=1e-3,delay=0,pick=None):
    ok=I.notna().rolling(look+1).sum().values>=look+1
    def w_(i):
        i=i-delay; x=np.where(ok[i],IV[i-skip]/IV[i-look]-1,-9.) if pick is None else np.where(ok[i],pick.random(IV.shape[1]),-9.); w=np.zeros(IV.shape[1]); w[np.argsort(-x,kind='stable')[:k]]=1/k; return w
    return sim(IP,irf,w_,'1963-07-01',cost)
b=E['E5 INDUSTRY'][0]
for a,z in (('1963','1969'),('1970','1979'),('1980','1989'),('1990','1999'),('2000','2009'),('2010','2019'),('2020','2025'),('2000','2025'),('2010','2025')): line(f'E5 {a}-{z}',b[a:z],mk,fr)
for n,kw in (('5 sessions later',dict(delay=5)),('30 bps',dict(cost=3e-3)),('3 industries',dict(k=3)),('5',dict(k=5)),('15',dict(k=15)),('20',dict(k=20)),('6 months',dict(look=126)),('9 months',dict(look=189)),('12 months, no skip',dict(skip=0))):
    x,to,ex=run(**kw); line(n,x,mk,fr,to,ex,'1999-12-31')
ew=I.mean(axis=1)['1963-07-01':]; line('all 49, equal weight',ew,mk,fr,split='1999-12-31'); print('E5 minus all 49:',{a+'-'+z:round(float((b-ew)[a:z].mean()*25200),2) for a,z in (('1963','1999'),('2000','2025'),('2010','2025'))},'t since 2000 %.2f'%((b-ew)['2000':].mean()/(b-ew)['2000':].std()*len(b['2000':])**.5))
mo=ff.rd('F-F_Momentum_Factor_daily.csv').iloc[:,0]
for a in ('1963','2000'):
    x=b[a:]; r=fr.reindex(x.index); A=np.column_stack([np.ones(len(x)),mk.reindex(x.index)-r,mo.reindex(x.index)]); y=(x-r).values; c,*_=np.linalg.lstsq(A,y,rcond=None); u=y-A@c; print(a,'after stock momentum: alpha %+.2f%% t %.2f, momentum beta %.2f'%(c[0]*25200,c[0]/(u.var()*np.linalg.inv(A.T@A)[0,0])**.5,c[2]))
g=np.random.default_rng(1); q=[]
for _ in range(200):
    x=run(pick=g)[0]; e=x-fr.reindex(x.index); m=(mk-fr).reindex(x.index); q.append((e.mean()-np.cov(e,m)[0,1]/m.var()*m.mean())*25200)
print('placebo alpha: mean %+.2f%% sd %.2f max %+.2f'%(np.mean(q),np.std(q),max(q)))
print('=== part C, funds that can be bought')
FAM={'C1 iShares':"IYE IYF IYG IYH IYJ IYK IYM IYR IYT IYW IYZ IAI IAK IAT IEO IEZ IHE IHF IHI ITA ITB".split(),'C2 SPDR':"XLB XLE XLF XLI XLK XLP XLU XLV XLY XLRE XLC XAR XBI XES XHB XHE XHS XME XOP XPH XRT XSD XSW XTL XTN KBE KRE KIE".split()}
raw=yf.download(sorted({f for v in FAM.values() for f in v}|{'SPY'}),start='1998-01-01',end='2025-11-01',auto_adjust=True,progress=False)['Close']; raw.to_pickle('sector.pkl'); print('missing',[c for c in raw if raw[c].notna().sum()==0]); out={}; sp=raw.SPY.pct_change(fill_method=None)
for n,f in FAM.items():
    P=raw.loc[raw.SPY.notna(),f].ffill(); V=P.values; c=np.cumsum(~np.isnan(V),0); r=fr.reindex(P.index).fillna(0); me=P.index.to_period('M'); st0=next(i for i in range(len(P)-1) if me[i]!=me[i+1] and (c[i]>=253).sum()>=9)
    def w_(i):
        e=c[i]>=253; x=np.where(e,V[i-21]/V[i-252]-1,-9.); k=max(2,round(e.sum()*10/49)); w=np.zeros(len(f)); w[np.argsort(-x,kind='stable')[:k]]=1/k; return w
    x,to,ex=sim(P,r,w_,P.index[st0+1]); print(n,'from',x.index[0].date(),'eligible at the end',int((c[-1]>=253).sum())); out[n]=line(n,x,sp,r,to,ex,'2015-12-31')
    al=P.pct_change(fill_method=None).mean(axis=1).reindex(x.index); line('  all funds of the family, equal',al,sp,r,split='2015-12-31'); d=x-al; print('  rule minus all its funds %+.2f%%/yr t %.2f'%(d.mean()*25200,d.mean()/d.std()*len(d)**.5)); line('  E5 on the same days',b.reindex(x.index).dropna(),mk,fr,split='2015-12-31')
ks=sorted(out,key=lambda k:out[k][1]); adj=0
for j,k in enumerate(ks): adj=max(adj,min(1,out[k][1]*(2-j))); print('VERDICT',k,'Holm p %.4f'%adj,'SHOWN' if adj<.05 and out[k][0]>0 and min(out[k][2])>0 else 'NOT SHOWN')
