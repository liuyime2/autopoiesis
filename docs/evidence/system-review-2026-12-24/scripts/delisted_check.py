"""Large US listings that ended between 2016 and mid-2021, named from public record before looking, against the cache.
Then asks the bars endpoint for the missing ones. Reads dates and counts only."""
import os,sys,json,time,requests
L='CELG RTN AGN TWX MON RHT TIF APC ESRX AET WFM RAI BRCM EMC LNKD SNDK COL ANDV XLNX ALXN SCG CA STI BBT HCN LLL BCR SPLS JOY KRFT LLTC STJ TSO CHTR HAR CPGX EGN NFX CXO NBL ETFC AMTD WCG DNB GGP DPS PCLN KORS HRS WLTW MYL VAR TCF FLIR FIT TMUS S CTL LM PVTL TSS WP FDC JEC USG VVC AVP TERP CY MLNX WBC DWDP ARNC UTX SYMC VIAB CBS HCP COH SWN CHK DNR WLL OAS GPOR HTZ JCP SHLD FTR WIN CZR BHGE PX'.split()
REN=set('HCN CPGX WLTW CTL JEC DWDP ARNC UTX SYMC HCP COH BBT KRFT PCLN KORS HRS TMUS CHTR S DNB FTR SWN CHK XLNX WLL OAS HTZ CZR BHGE CBS'.split()); T=[x for x in L if x not in REN]
m=json.load(open(sys.argv[1]+'/manifest.json')); have=m['symbols']; tick={v.get('ticker',k) for k,v in have.items()}; miss=[x for x in T if x not in tick]
print('ended names checked',len(T),'| in cache',len(T)-len(miss),'| missing',len(miss),miss); H={'APCA-API-KEY-ID':os.environ['ALPACA_API_KEY'],'APCA-API-SECRET-KEY':os.environ['ALPACA_SECRET_KEY']}; g=[]
for x in miss:
    r=requests.get(f'https://data.alpaca.markets/v2/stocks/{x}/bars',params=dict(timeframe='1Day',start='2016-01-04',end='2021-07-30',adjustment='all',feed='sip',limit=10000),headers=H,timeout=60); b=(r.json().get('bars') or []) if r.ok else []; time.sleep(.35)
    g.append((x,len(b),b[-1]['t'][:10] if b else '-'))
print('bars exist for',sum(n>0 for _,n,_ in g),'of the missing:',g)
A={a['symbol']:a['status'] for a in m.get('assets',[])}; print('requested but empty',[x for x in miss if x in A],'| never requested',len([x for x in miss if x not in A])); print('dropped',m.get('dropped'))
