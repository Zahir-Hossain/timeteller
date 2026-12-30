# How far apart are the folds? Ridge to ridge distance from how alike two places are as a function of the distance between them on the smooth starting surface.
import numpy as np,sys
from see import load
from export import nrm,A,fp,ip
from scipy.spatial import cKDTree
def spacing(tag,T0,gmin=1.5,gmax=1.95,show=0):
    T,g,P,Q=load(f'b{tag}.bin','s56.bin'); X=P[0]; out=[]
    for k in [i for i in range(len(g)) if gmin<g[i]<gmax]:
        p=np.ascontiguousarray(P[k],np.float32); o=np.zeros(len(p),np.float32); A.ao(fp(p),fp(nrm(p,T)),len(p),ip(np.ascontiguousarray(T,np.int32)),len(T),120,fp(o)); keep=np.abs(X[:,1])>.22; t=cKDTree(X); 
        r=np.linspace(0,9*T0 if T0<.15 else 1.1,46); s=o.copy(); nb=t.query_ball_point(X,3.2*T0); m=np.array([o[n].mean() for n in nb]); s=(o-m)*keep; rng=np.random.default_rng(1); i=rng.choice(np.where(keep)[0],500,replace=False); D=np.sqrt(np.maximum(0,(X[i]**2).sum(1)[:,None]+(X**2).sum(1)[None]-2*X[i]@X.T)); ok=keep[None]&(D<r[-1]); b=np.digitize(D[ok],r); v=(s[i][:,None]*s[None])[ok]; c=np.array([v[b==j].mean() if (b==j).any() else np.nan for j in range(1,len(r))]); c/=c[0]; rc=(r[1:]+r[:-1])/2; j=int(np.nanargmin(c)); q=j+int(np.nanargmax(c[j:])); out.append((float(g[k]),rc[q]/T0,2*rc[j]/T0,float(c[j]),float(c[q])))
    return out
if __name__=='__main__':
    for tag,T0 in (('05',.05),('08',.08),('13',.13)):
        try: O=spacing(tag,T0); print(tag,[tuple(round(x,2) for x in q) for q in O[::2]]); print('   mean ridge to ridge, in skin thicknesses: from first peak %.2f, twice the first dip %.2f'%(np.mean([q[1] for q in O]),np.mean([q[2] for q in O])))
        except Exception as e: print(tag,'-',e)
