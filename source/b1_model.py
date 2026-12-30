import warnings; warnings.filterwarnings('ignore')
import numpy as np, mujoco, myo_sim, pickle, sys
from myo_sim.markersets import add_markerset
from myo_sim.scaling import scale_spec, default_scale_groups
from b1_load import load
MASS=618.23/9.81
def build(scales=None):
    spec=myo_sim.load_spec('myofullbody')
    if scales: spec=scale_spec(spec,scales,total_mass=MASS)
    add_markerset(spec,'bath_running'); m=spec.compile(); return spec,m
def sites(m,d,names): return np.array([d.site_xpos[m.site(n).id] for n in names])
def static_mean():
    s=load('Static_1'); X=np.nanmean(s['X'][100:600],0); return dict(zip(s['lab'],X))
def scale_factors(m):
    d=mujoco.MjData(m); mujoco.mj_forward(m,d); S=static_mean()
    P=lambda n:d.site_xpos[m.site(n).id]
    r=lambda a,b:np.linalg.norm(S[a]-S[b])/np.linalg.norm(P(a)-P(b))
    mid=lambda D,*n:np.mean([D(k) for k in n],0)
    f={}
    f['pelvis']=np.mean([r('RASIS','LASIS'),r('RPSIS','LPSIS'),r('RASIS','RPSIS'),r('LASIS','LPSIS')])
    f['femur']=np.mean([r('RFT','RFLE'),r('LFT','LFLE')])
    f['tibia']=np.mean([r('RFLE','RFAL'),r('LFLE','LFAL')])
    f['foot']=np.mean([r('RCAL','RHAL'),r('LCAL','LHAL')])
    sp=lambda D:np.linalg.norm(mid(D,'SJN','CV7')-mid(D,'RASIS','LASIS','RPSIS','LPSIS'))
    f['torso']=sp(S.__getitem__)/sp(P)
    f['humerus']=np.mean([r('RSAJ','RHLE'),r('LSAJ','LHLE')])
    fo=lambda D,s:np.linalg.norm(D(s+'HLE')-mid(D,s+'RSP',s+'USP'))
    f['forearm']=np.mean([fo(S.__getitem__,s)/fo(P,s) for s in 'RL'])
    return f
if __name__=='__main__':
    spec,m=build(); f=scale_factors(m); print({k:round(v,3) for k,v in f.items()})
    g=default_scale_groups; import inspect; print(inspect.signature(g)); print(inspect.getdoc(g)[:900])
    try: print({k:(v if not hasattr(v,'__len__') else list(v)[:12]) for k,v in g(spec).items()})
    except Exception as e: print('ERR',e)
def scales_for(spec,f):
    out={}
    for g in default_scale_groups(spec):
        for b in g:
            n=b.lower()
            k=('pelvis' if n in('pelvis','myolegs_root','sacrum','full body') else 'femur' if n.startswith(('femur','patella')) else 'tibia' if n.startswith('tibia')
               else 'foot' if n.startswith(('talus','calcn','toes')) else 'humerus' if n.startswith(('hum',)) else 'torso' if n.startswith(('lumbar','abdomen','torso','head','neck','cervical','chest','clav','scap','arm_att','myoarm'))
               and not n.startswith('scaphoid') else 'forearm')
            out[b]=float(f[k])
    return out
def model():
    spec,m=build(); f=scale_factors(m); sc=scales_for(spec,f); spec2,m2=build(sc); return m2,f,sc
