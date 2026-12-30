import ezc3d, numpy as np
from scipy.signal import butter, filtfilt
D='/home/claude/samples/data/p6/P006/P006_%s.c3d'
def load(name):
    c=ezc3d.c3d(D%name,extract_forceplat_data=True); X=c['data']['points'][:3].transpose(2,1,0)/1000.; lab=c['parameters']['POINT']['LABELS']['value']
    out=[]
    for p in c['data']['platform']: out.append((p['force'].T, p['moment'].T/1000., p['origin'].copy()/1000., p['corners'].T/1000., p['center_of_pressure'].T/1000.))
    return dict(X=X,lab=lab,fps=250.,pl=out,afps=1500.)
def lp(x,fc,fs,ax=0,n=2):
    b,a=butter(n,fc/(fs/2)); return filtfilt(b,a,x,axis=ax)
