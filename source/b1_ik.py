from b1_model import *
sc,f=pickle.load(open('data/scales.pkl','rb')); _,m=build(sc); d=mujoco.MjData(m)
jn=[m.joint(i).name for i in range(m.njnt)]
dep={}
for e in range(m.neq):
    j1,j2=int(m.eq_obj1id[e]),int(m.eq_obj2id[e]); dep[j1]=(j2,m.eq_data[e,:5].copy())
qa=lambda j:m.jnt_qposadr[j]; da=lambda j:m.jnt_dofadr[j]
lock=[j for j in range(m.njnt) if not jn[j].startswith('hip_') and (any(k in jn[j] for k in('cmc_','mp_flex','ip_flex','mcp','pm2','pm3','pm4','pm5','md2','md3','md4','md5')) or jn[j] in('flexion_r','flexion_l','deviation_r','deviation_l'))]
ind=[j for j in range(1,m.njnt) if j not in dep and j not in lock]
if __name__=='__main__': print('independent',[jn[j] for j in ind]); print('dependent',[(jn[a],jn[b[0]] if b[0]>=0 else None) for a,b in dep.items()][:60])
def order():
    o=[];
    def v(j):
        if j in o: return
        if dep[j][0] in dep: v(dep[j][0])
        o.append(j)
    for j in dep: v(j)
    return o
ORD=order()
def apply_dep(q):
    for j in ORD:
        k,c=dep[j]; x=(q[qa(k)]-m.qpos0[qa(k)]) if k>=0 else 0.; q[qa(j)]=m.qpos0[qa(j)]+c[0]+x*(c[1]+x*(c[2]+x*(c[3]+x*c[4])))
    return q
def Nmat(q):
    N=np.zeros((m.nv,6+len(ind))); N[:6,:6]=np.eye(6)
    for i,j in enumerate(ind): N[da(j),6+i]=1
    for j in ORD:
        k,c=dep[j]
        if k<0: continue
        x=q[qa(k)]-m.qpos0[qa(k)]; N[da(j)]=N[da(k)]*(c[1]+x*(2*c[2]+x*(3*c[3]+x*4*c[4])))
    return N
W={}
for n in 'SJN CV7 LSAJ RSAJ LHLE RHLE LRSP LUSP RRSP RUSP'.split(): W[n]=.7
for n in 'RASIS LASIS RPSIS LPSIS'.split(): W[n]=2.
for s in 'RL':
    for n in 'TH1 TH2 TH3 TH4 SK1 SK2 SK3 SK4'.split(): W[s+n]=1.
    for n in 'FLE FAL CAL HAL'.split(): W[s+n]=1.5
    for n in '5MTP B5MTP PT FT1 FT2 FT3 FT4 FT5'.split(): W[s+n]=.8
STAT={**W,**{s+n:1.5 for s in 'RL' for n in('FT','FME','TAM','1MTP','B1MTP')}}
regw=np.array([.02 if any(k in jn[j] for k in('bending','rotation','flex_ext')) else .006 for j in ind]); 
def solve(q,targ,w,iters=25,reg=1.,q0=None):
    names=[n for n in w if n in targ and np.isfinite(targ[n]).all()]; ids=[m.site(n).id for n in names]; T=np.array([targ[n] for n in names]); ww=np.sqrt(np.array([w[n] for n in names]))[:,None]
    q=q.copy(); q0=(q0 if q0 is not None else m.qpos0); J=np.zeros((3,m.nv)); lam=1e-4
    for it in range(iters):
        apply_dep(q); d.qpos[:]=q; mujoco.mj_kinematics(m,d); mujoco.mj_comPos(m,d)
        r=(T-d.site_xpos[ids])*ww; N=Nmat(q); A=[]
        for i,s in enumerate(ids): mujoco.mj_jacSite(m,d,J,None,s); A.append(J@N*ww[i])
        A=np.vstack(A); xq=np.array([q[qa(j)]-q0[qa(j)] for j in ind])
        R=np.hstack([np.zeros((len(ind),6)),np.diag(regw*reg)]); H=A.T@A+R.T@R+lam*np.eye(A.shape[1]); g=A.T@r.ravel()-R.T@(regw*reg*xq)
        dx=np.linalg.solve(H,g); dq=N@dx; mujoco.mj_integratePos(m,q,dq,1.)
        for j in ind:
            if m.jnt_limited[j]: q[qa(j)]=np.clip(q[qa(j)],*m.jnt_range[j])
        if np.abs(dx).max()<1e-5: break
    apply_dep(q); d.qpos[:]=q; mujoco.mj_kinematics(m,d); e=np.linalg.norm(T-d.site_xpos[ids],axis=1)
    return q,np.sqrt((e**2).mean()),dict(zip(names,e))
def calibrate():
    S=static_mean(); q=m.qpos0.copy(); 
    # face the runner along +x
    P=np.mean([S[k] for k in('RASIS','LASIS','RPSIS','LPSIS')],0); 
    mujoco.mj_forward(m,d); fwd=np.mean([d.site_xpos[m.site(k).id] for k in('RASIS','LASIS')],0)-np.mean([d.site_xpos[m.site(k).id] for k in('RPSIS','LPSIS')],0)
    fs=np.mean([S[k] for k in('RASIS','LASIS')],0)-np.mean([S[k] for k in('RPSIS','LPSIS')],0)
    a=np.arctan2(fs[1],fs[0])-np.arctan2(fwd[1],fwd[0]); qz=np.array([np.cos(a/2),0,0,np.sin(a/2)]); qq=np.zeros(4); mujoco.mju_mulQuat(qq,qz,q[3:7]); q[3:7]=qq
    d.qpos[:]=q; mujoco.mj_kinematics(m,d); q[:3]+=P-np.mean([d.site_xpos[m.site(k).id] for k in('RASIS','LASIS','RPSIS','LPSIS')],0)
    anat={k:v for k,v in STAT.items() if not(k[1:3] in('TH','SK') or k[1:4] in('FT1','FT2','FT3','FT4','FT5'))}
    q,e,E=solve(q,S,anat,80); 
    if __name__=='__main__': print('static RMS mm (anatomical)',round(e*1000,1),{k:round(v*1000) for k,v in sorted(E.items(),key=lambda x:-x[1])[:8]})
    for n in STAT:
        if n in S and np.isfinite(S[n]).all():
            s=m.site(n).id; b=m.site_bodyid[s]; m.site_pos[s]=d.xmat[b].reshape(3,3).T@(S[n]-d.xpos[b])
    return q
if __name__=='__main__':
    q=calibrate(); print({jn[j]:round(float(np.degrees(q[qa(j)])),1) for j in ind})
    t=load('flatrun_norm_1'); import time; t0=time.time(); es=[]
    for k in range(0,200,4):
        q,e,E=solve(q,dict(zip(t['lab'],t['X'][5000+k])),W,60 if k==0 else 6); es.append(e*1000)
    print('running RMS mm',np.round(es,1).max(),np.mean(es).round(1),'worst',{k:round(v*1000) for k,v in sorted(E.items(),key=lambda x:-x[1])[:6]},time.time()-t0,'s')
