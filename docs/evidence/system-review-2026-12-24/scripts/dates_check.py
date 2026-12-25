"""Are the earnings dates right? Volume around them against the 63-session median. Reads no return."""
import sys,json,pathlib; sys.path[:0]=['src','tools']
import numpy as np; from signal_breadth import load; from autopoiesis.research import breadth
phase,R=sys.argv[1],pathlib.Path(sys.argv[2]); p,s,e=load(phase,R); breadth.attach_events(p,json.loads((R/'earnings_dates.json').read_text())); Z=[]
for c,n in enumerate(p.symbols):
    for k in p.events.get(n,()):
        if s<=k<e-5 and p.count[k,c]>200: v=np.nan_to_num(p.volume[k-68:k+5,c]); m=np.median(v[:63]); m>0 and Z.append(v[63:]/m)
Z=np.array(Z); print(phase,len(Z),'events; median volume multiple by session from the date:',{k-5:round(float(x),2) for k,x in enumerate(np.median(Z,0))},'| peak is session 0 or +1 in %.0f%%'%(100*np.isin(Z.argmax(1),(5,6)).mean()))
