import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Overnight member items -> scoring queue. No return is read here."""
import json,glob,pickle,bisect,datetime as dt; from zoneinfo import ZoneInfo; from collections import Counter; S=LAB; NY=ZoneInfo('America/New_York')
d=pickle.load(open(S+'/fw.pkl','rb')); cal=[c for c in d['cal'] if c>='2026-05-28']; M={k:set(v) for k,v in d['M'].items()}; seen=set(); out=[]; anyn=set(); c=Counter()
for f in sorted(glob.glob(S+'/news_m*.jsonl')):
    for l in open(f):
        x=json.loads(l)
        if x['id'] in seen: continue
        seen.add(x['id']); c['all']+=1
        if not 1<=len(x['y'])<=3: continue
        t=dt.datetime.fromisoformat(x['t'].replace('Z','+00:00')).astimezone(NY); day=t.date().isoformat(); m=t.hour*60+t.minute
        i=bisect.bisect_left(cal,day); isd=i<len(cal) and cal[i]==day
        if isd and m<570: s=i; ov=True                       # before today's open
        elif isd and m<960: s=i+1; ov=False                  # during the session: known by the next open, not overnight
        else: s=i+1 if isd else i; ov=True
        if s>=len(cal) or cal[s][:7] not in M: continue
        for y in x['y']:
            if y in M[cal[s][:7]]:
                anyn.add((y,cal[s])); c['member']+=1
                if ov: out.append(dict(k=f"{x['id']}:{y}",sym=y,d=cal[s],h=x['h'],s=x['s'])); c['overnight']+=1
out={o['k']:o for o in out}; open(S+'/queue.jsonl','w').write('\n'.join(json.dumps(o) for o in out.values())+'\n'); pickle.dump(anyn,open(S+'/anynews.pkl','wb')); print(c,len(out),'name-days with overnight news',len({(o['sym'],o['d']) for o in out.values()}),'with any news',len(anyn))
