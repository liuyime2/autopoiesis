"""20 random rows of managers.json counted again from the SEC's files with pandas; shares no code with tools/fetch_managers.py.

    python docs/evidence/rounds/managers_check.py REPLAY
"""
import glob, json, random, sys, zipfile
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
R = sys.argv[1].rstrip("/") + "/"
def tsv(z,n,cols):
    f=[x for x in z.namelist() if x.upper().endswith(n)][0]
    return pd.read_csv(z.open(f),sep='\t',usecols=cols,dtype=str,keep_default_na=False,quoting=3,on_bad_lines='skip',encoding='utf-8-sig',encoding_errors='replace')
def one(path):
    z=zipfile.ZipFile(path)
    s=tsv(z,'SUBMISSION.TSV',['ACCESSION_NUMBER','FILING_DATE','SUBMISSIONTYPE','CIK','PERIODOFREPORT'])
    s['end']=pd.to_datetime(s.PERIODOFREPORT,format='%d-%b-%Y'); lag=(pd.to_datetime(s.FILING_DATE,format='%d-%b-%Y')-s.end).dt.days
    s=s[(s.SUBMISSIONTYPE=='13F-HR')&(lag>0)&(lag<=48)]
    i=tsv(z,'INFOTABLE.TSV',['ACCESSION_NUMBER','CUSIP','SSHPRNAMT','SSHPRNAMTTYPE','PUTCALL'])
    i=i[(i.SSHPRNAMTTYPE.str.strip()=='SH')&(i.PUTCALL.str.strip()=='')&(~i.SSHPRNAMT.str.strip().isin(['','0']))]
    m=i.merge(s[['ACCESSION_NUMBER','CIK','end']],on='ACCESSION_NUMBER')
    m['CUSIP']=m.CUSIP.str.strip().str.upper().str.zfill(9)
    return m[['end','CIK','CUSIP']].drop_duplicates()
def fails(path):
    z=zipfile.ZipFile(path); rows=[l.split('|') for l in z.read(z.namelist()[0]).decode('latin-1').splitlines()[1:]]
    return pd.DataFrame([(r[0].strip(),r[1].strip().upper().zfill(9),r[2].strip()) for r in rows if len(r)>3 and r[0].strip().isdigit() and r[2].strip()],columns=['d','CUSIP','t'])
if __name__=='__main__':
    J=json.load(open(R+'managers.json')); rows=[(t,*r) for t,v in J.items() for r in v]; random.seed(20261231)
    pick=random.sample(rows,12)+random.sample([r for r in rows if r[3]>=300],8)
    with ProcessPoolExecutor(8) as p:
        H=pd.concat(p.map(one,sorted(glob.glob(R+'sec-13f/*.zip')))).drop_duplicates(); F=pd.concat(p.map(fails,sorted(glob.glob(R+'sec-failed-deliveries/*.zip'))))
    F['d']=pd.to_datetime(F.d); ok=0
    for t,day,ch,n in pick:
        k=pd.Timestamp(day); end=k-pd.Timedelta(days=49); prev=end-pd.offsets.QuarterEnd(1)
        f=F[(F.d<k)&(F.d>=k-pd.Timedelta(days=200))].sort_values('d',kind='stable').drop_duplicates('CUSIP',keep='last'); c=set(f[f.t==t].CUSIP)
        a,b=H[H.end==prev],H[H.end==end]; both=set(a.CIK)&set(b.CIK)
        a,b=[x[x.CIK.isin(both)&x.CUSIP.isin(c)] for x in (a,b)]
        u=pd.concat([a,b]).drop_duplicates(['CIK','CUSIP']).CUSIP.value_counts(); c={x for x in c if u.get(x,0)>=20}
        was,now=a[a.CUSIP.isin(c)].CIK.nunique(),b[b.CUSIP.isin(c)].CIK.nunique(); got=(now-was)/len(both)
        same=now==n and abs(got-ch)<1e-12; ok+=same; print(t,day,'file',n,f'{ch:+.5f}','again',now,f'{got:+.5f}','same' if same else 'DIFFERENT',flush=True)
    print(ok,'of',len(pick),'the same')
