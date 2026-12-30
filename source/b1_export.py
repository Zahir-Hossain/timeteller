import b1_ik as I, b1_model as B, pickle, numpy as np, mujoco, json, zlib, fast_simplification as fs, os
from b1_run import TR
I.calibrate(); m,d=I.m,I.d; OUT='glass-runner/data'; os.makedirs(OUT,exist_ok=True); K=11; NF=48
# bones
verts=[];faces=[];vb=[];bodies={}; nv=0
tot=0; RIBS={"torso":.45,"chest_r":.7,"head":.4,"neck":.35}
for g in range(m.ngeom):
    if m.geom_type[g]!=mujoco.mjtGeom.mjGEOM_MESH: continue
    me=m.geom_dataid[g]; b=int(m.geom_bodyid[g]); 
    if b==0: continue
    V=m.mesh_vert[m.mesh_vertadr[me]:m.mesh_vertadr[me]+m.mesh_vertnum[me]].astype(np.float32); F=m.mesh_face[m.mesh_faceadr[me]:m.mesh_faceadr[me]+m.mesh_facenum[me]].astype(np.int32)
    n=len(F); target=int(min(n,max(180,min(3200,n*.16)))) if "rib" not in m.mesh(me).name.lower() and m.body(b).name not in RIBS else int(n*RIBS.get(m.body(b).name,.6))
    if n>target*1.1: V,F=fs.simplify(V,F,target_reduction=1-target/n)
    R=np.zeros(9); mujoco.mju_quat2Mat(R,m.geom_quat[g]); V=V@R.reshape(3,3).T+m.geom_pos[g]
    bi=bodies.setdefault(b,len(bodies)); verts.append(V); faces.append(F+nv); vb.append(np.full(len(V),bi)); nv+=len(V)
V=np.vstack(verts); F=np.vstack(faces); vb=np.concatenate(vb); print('bones verts',len(V),'faces',len(F),'bodies',len(bodies))
bl=list(bodies); an=[m.actuator(i).name for i in range(m.nu)]; ten=m.actuator_trnid[:,0]
def path(t):
    a,n=d.ten_wrapadr[t],d.ten_wrapnum[t]; P=d.wrap_xpos.reshape(-1,3)[a:a+n]
    s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(P,axis=0),axis=1))]; u=np.linspace(0,s[-1],K); return np.stack([np.interp(u,s,P[:,k]) for k in range(3)],1)
man={'K':K,'frames':NF,'trials':[],'bodies':[m.body(b).name for b in bl],'muscles':[[a,round(float(m.actuator_gainprm[i,2]))] for i,a in enumerate(an)],'mass':round(B.MASS,1)}
bt=[];mp=[];fr=[];gr=[]
for key,(nm,sp) in TR.items():
    r=pickle.load(open(f'data/run_{key}.pkl','rb')); x0=None
    for k in range(NF):
        q=r['q'][k]-r['dq']*(k/NF); q[3:7]/=np.linalg.norm(q[3:7]); d.qpos[:]=I.apply_dep(q); mujoco.mj_fwdPosition(m,d)
        if x0 is None: x0=np.array([d.xpos[m.body('pelvis').id][0],d.xpos[m.body('pelvis').id][1],0]); 
        bt.append(np.hstack([d.xpos[bl]-x0,d.xquat[bl]])); mp.append(np.stack([path(t) for t in ten])-x0)
        e=r['ex'][k].copy(); e[:,3:6]-=x0; e[np.abs(e[:,2])<20]=0; gr.append(e[:,:6])
    fr.append(r['frc']); an_=r['an']; ach=r['frc'][:,[an_.index(n) for n in('soleus_r','gasmed_r','gaslat_r')]].sum(1).max()/(B.MASS*9.81)
    leg=lambda n:round(float(max(r['frc'][:,an_.index(n+s)].max() for s in('_r','_l'))/(B.MASS*9.81)),2)
    man['trials'].append(dict(name=nm,speed=sp,stride=round(r['T'],3),belt=round(r['v0'],2),grf=round(float(r['ex'][:,:,2].max()/(B.MASS*9.81)),2),achilles=round(float(ach),1),ik=round(float(r['E'].mean()*1000),1)))
bt=np.array(bt);mp=np.array(mp);fr=np.vstack(fr);gr=np.array(gr); print(bt.shape,mp.shape,fr.shape,fr.max()); print(man['trials'])
def d16(a,scale,ax=0):
    q=np.round(a*scale).astype(np.int16); return q
def delta(q): return np.diff(q,axis=0,prepend=0).astype(np.int16)
def split(q): b=q.astype('<i2').tobytes(); a=np.frombuffer(b,np.uint8).reshape(-1,2); return a[:,0].tobytes()+a[:,1].tobytes()
T=NF*len(TR)
parts={'v':np.round(V*10000).astype(np.int16),'vb':vb.astype(np.int16),'f':np.diff(F.ravel(),prepend=0),'bp':delta(d16(bt[:,:,:3],8000)),'bq':delta(d16(bt[:,:,3:],16000)),'mp':delta(d16(mp,2000)).transpose(1,2,3,0),'fr':np.round(np.clip(fr,0,None)/2).astype(np.int16).T,'gr':delta(np.concatenate([d16(gr[:,:,:3],5),d16(gr[:,:,3:],5000)],2))}
blob=b''; man['parts']={}
for k,a in parts.items():
    if k=='f': raw=a.astype('<i4').tobytes(); 
    else: raw=split(a)
    z=zlib.compress(raw,9); man['parts'][k]=dict(off=len(blob),len=len(z),shape=list(a.shape)); blob+=z; print(k,a.shape,round(len(z)/1e3),'KB')
man['nv']=len(V); man['nf']=len(F); open(OUT+'/runner.bin','wb').write(blob); json.dump(man,open(OUT+'/runner.json','w'),separators=(',',':')); print('total MB',len(blob)/1e6)
