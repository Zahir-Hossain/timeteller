import b1_model as B, pickle, numpy as np, mujoco, sys, time
f0={'pelvis':1.038,'femur':1.094,'tibia':1.135,'foot':1.103,'torso':.896,'humerus':1.018,'forearm':1.065}
import os
if __name__=='__main__' and '--rescale' in sys.argv:
    spec,_=B.build(); pickle.dump((B.scales_for(spec,f0),f0),open('data/scales.pkl','wb'))
import b1_ik as I
from b1_load import load, lp
from scipy.optimize import lsq_linear
from scipy.interpolate import interp1d
m,d=I.m,I.d; G=9.81; FS=250; FC=14.
TR={'walk_slow_1':('Walk','3 km/h'),'walk_fast_1':('Fast walk','5 km/h'),'flatrun_fixed_1':('Run','12 km/h'),'flatrun_norm_1':('Fast run','15.3 km/h'),'flatrun_fast_1':('Hard run','16.8 km/h')}
NF=48
def forces(t):
    """Force, pressure point and free moment per plate, all from signals filtered like the motion."""
    out=[]
    for F,M,o,c,cop in t['pl']:
        z=F[:,2]; quiet=z<40; idx=np.arange(len(z)); C=c.mean(0)
        # moment about the plate's top centre, recovered from the raw pressure point
        Wr=np.hstack([F,M])
        if quiet.sum()>500:   # treadmill plates drift while empty: take each empty stretch as zero
            Wr=Wr-np.stack([np.interp(idx,idx[quiet][::30],lp(Wr[quiet][:,k],5,1500)[::30]) for k in range(6)],1)
        Wr=lp(Wr,FC,1500); f=Wr[:,:3]; mo=Wr[:,3:]; fz=np.where(f[:,2]>30,f[:,2],np.nan)
        p=np.stack([-mo[:,1]/fz,mo[:,0]/fz],1); ref=np.nanmedian((cop[:,:2]-p)[z>400],0); 
        tz=mo[:,2]-(p[:,0]*f[:,1]-p[:,1]*f[:,0])
        out.append((f,np.c_[p+ref,np.zeros(len(p))],np.nan_to_num(tz)))
    return out
def run(name):
    t=load(name); lab=t['lab']; X=t['X']; q=I.calibrate(); pf=forces(t)
    a0=int(len(X)*.4); span=int(FS*3.2)
    # inverse kinematics
    Q=np.zeros((span,m.nq)); E=np.zeros(span)
    for k in range(span):
        q,e,_=I.solve(q,dict(zip(lab,X[a0+k])),I.W,80 if k==0 else 10); Q[k]=q; E[k]=e
    # smooth in generalised coordinates; root quaternion kept continuous
    for k in range(1,span):
        if Q[k,3:7]@Q[k-1,3:7]<0: Q[k,3:7]*=-1
    Q=lp(Q,FC,FS); Q[:,3:7]/=np.linalg.norm(Q[:,3:7],axis=1,keepdims=True)
    for k in range(span): I.apply_dep(Q[k])
    V=np.zeros((span,m.nv)); 
    for k in range(1,span-1): mujoco.mj_differentiatePos(m,V[k],2/FS,Q[k-1],Q[k+1])
    A=np.gradient(V,1/FS,axis=0)
    # ground force per plate at 250 Hz, filtered like the motion
    R=[]
    for f,c,tz in pf:
        sl=slice(a0*6,(a0+span)*6,6); R.append((f[sl],c[sl],tz[sl]))
    side={s:[lab.index(s+n) for n in('CAL','HAL','5MTP')] for s in 'RL'}
    foot={s:np.nanmean(X[a0:a0+span][:,side[s]],1) for s in 'RL'}
    low={s:np.nanmin(X[a0:a0+span][:,side[s],2],1) for s in 'RL'}
    ext=np.zeros((span,2,7))   # force, point, free moment; R then L
    for f,c,tz in R:
        for k in range(span):
            if f[k,2]<40 or not np.isfinite(c[k]).all(): continue
            s=min('RL',key=lambda s:np.linalg.norm(foot[s][k,:2]-c[k,:2])+3*low[s][k]); j='RL'.index(s)
            w0,w1=ext[k,j,2],f[k,2]; p=(ext[k,j,3:6]*w0+c[k]*w1)/(w0+w1); ext[k,j,:3]+=f[k]; ext[k,j,3:6]=p; ext[k,j,6]+=tz[k]
    # right foot strikes
    on=ext[:,0,2]>60; hs=[k for k in range(5,span) if on[k] and not on[k-1] and on[k:k+20].all()]
    hs=[h for h in hs if h>25]; T=np.diff(hs); a,b=hs[0],hs[1]; print(name,'IK RMS mm',round(E.mean()*1000,1),'max',round(E.max()*1000,1),'stride s',np.round(T/FS,3),flush=True)
    m.opt.disableflags|=int(mujoco.mjtDisableBit.mjDSBL_CONSTRAINT)|int(mujoco.mjtDisableBit.mjDSBL_ACTUATION)
    ts=np.linspace(a,b,NF,endpoint=False); it=lambda Y:interp1d(np.arange(span),Y,axis=0)(ts)
    q_,v_,ac,ex=it(Q),it(V),it(A),it(ext); 
    for k in range(NF): ex[k]=ext[int(round(ts[k]))]
    q_[:,3:7]/=np.linalg.norm(q_[:,3:7],axis=1,keepdims=True)
    foots=[m.body('calcn_r').id,m.body('calcn_l').id]; nu=m.nu
    act=np.zeros((NF,nu)); frc=np.zeros((NF,nu)); res=np.zeros((NF,6)); rsv=np.zeros((NF,len(I.ind))); tq=np.zeros((NF,len(I.ind)))
    # Subtalar and toe joints: ligaments take the load, as in most running studies.
    # Asking the muscles alone to balance them switched the shin muscle fully on at push-off.
    rs=np.array([4. if I.jn[j].startswith(('hip','knee','ankle')) else 1e4 if I.jn[j].startswith(('subt','mtp')) else 10. for j in I.ind])
    for k in range(NF):
        d.qpos[:]=I.apply_dep(q_[k]); d.qvel[:]=v_[k]; d.qacc[:]=ac[k]; mujoco.mj_inverse(m,d); tau=d.qfrc_inverse.copy()
        for j,bd in enumerate(foots):
            if ex[k,j,2]>1: mujoco.mj_applyFT(m,d,-ex[k,j,:3],np.array([0,0,-ex[k,j,6]]),ex[k,j,3:6],bd,tau)
        mujoco.mj_fwdPosition(m,d); mujoco.mj_fwdVelocity(m,d)
        N=I.Nmat(d.qpos); u=N.T@tau; res[k]=u[:6]
        Mo=np.zeros((nu,m.nv)); mujoco.mju_sparse2dense(Mo,d.actuator_moment,d.moment_rownnz,d.moment_rowadr,d.moment_colind)
        g=np.zeros(nu); bi=np.zeros(nu)
        for i in range(nu):
            L,Ve,lr,ac0=d.actuator_length[i],d.actuator_velocity[i],m.actuator_lengthrange[i],m.actuator_acc0[i]
            g[i]=mujoco.mju_muscleGain(L,Ve,lr,ac0,m.actuator_gainprm[i,:9]); bi[i]=mujoco.mju_muscleBias(L,lr,ac0,m.actuator_biasprm[i,:9])
        MN=(Mo@N)[:,6:]                      # muscle x independent joint
        rhs=u[6:]-MN.T@bi; Aeq=(MN*g[:,None]).T
        # An unmeasured hand and forearm carries no load worth solving; it is left to the reserves.
        S=lsq_linear(np.vstack([Aeq/rs[:,None],np.eye(nu)]),np.r_[rhs/rs,np.zeros(nu)],(0,1),method='trf',lsmr_tol='auto',max_iter=60)
        act[k]=S.x; frc[k]=-(g*S.x+bi); tq[k]=u[6:]; rsv[k]=rhs-Aeq@S.x
    m.opt.disableflags=0
    BW=B.MASS*G; nm=[I.jn[j] for j in I.ind]; leg=[i for i,n in enumerate(nm) if n.endswith('_r') and n.startswith(('hip','knee','ankle'))]
    print('  GRF peak BW',np.round(ex[:,:,2].max()/BW,2),'| root residual force % of peak GRF, RMS',np.round(np.sqrt((res[:,:3]**2).mean(0))/ex[:,:,2].max()*100,1),'moment RMS Nm',np.round(np.sqrt((res[:,3:]**2).mean(0)),1))
    for i in leg: print('   ',nm[i],'peak moment Nm/kg',np.round(tq[:,i].min()/B.MASS,2),np.round(tq[:,i].max()/B.MASS,2),'reserve peak Nm',np.round(np.abs(rsv[:,i]).max(),1))
    an=[m.actuator(i).name for i in range(nu)]
    pk={n:round(float(frc[:,an.index(n)].max()/BW),2) for n in('soleus_r','gasmed_r','gaslat_r','vaslat_r','vasint_r','recfem_r','glmax1_r','glmed1_r','iliacus_r','psoas_r','bflh_r','tibant_r') if n in an}; print('    peak force in body weights',pk,'saturated',int((act>.98).any(0).sum()))
    ach=frc[:,[an.index(n) for n in('soleus_r','gasmed_r','gaslat_r')]].sum(1); print('    Achilles peak BW',round(ach.max()/BW,2))
    pickle.dump(dict(dq=Q[b]-Q[a],v0=float(-np.median(np.gradient(X[a0:a0+span,lab.index('R5MTP'),0])[ext[:,0,2]>600]*FS)),q=q_,ex=ex,act=act,frc=frc,tq=tq,rsv=rsv,res=res,T=(b-a)/FS,E=E,an=an,nm=nm),open(f'data/run_{name}.pkl','wb'))
if __name__=='__main__':
    for n in (sys.argv[1].split(',') if len(sys.argv)>1 and not sys.argv[1].startswith('-') else TR): t0=time.time(); run(n); print('   ',round(time.time()-t0),'s',flush=True)
