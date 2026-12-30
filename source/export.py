import numpy as np,zlib,json,base64,ctypes as C,sys,os
from scipy.spatial import ConvexHull
from see import load
A=C.CDLL('./libao.so'); fp=lambda a:a.ctypes.data_as(C.POINTER(C.c_float)); ip=lambda a:a.ctypes.data_as(C.POINTER(C.c_int))
OUT='/home/claude/misc/site/fold-a-brain/data/'; os.makedirs(OUT,exist_ok=True)
def pack(name,b): z=zlib.compress(b,9); open(OUT+name+'-packed.json','w').write('["'+base64.b64encode(z).decode()+'"]'); return len(z)
def nrm(P,T): n=np.cross(P[T[:,1]]-P[T[:,0]],P[T[:,2]]-P[T[:,0]]); m=np.zeros_like(P); [np.add.at(m,T[:,k],n) for k in range(3)]; return np.ascontiguousarray(m/(np.linalg.norm(m,axis=1)[:,None]+1e-12),np.float32)
area=lambda P,T: .5*np.linalg.norm(np.cross(P[T[:,1]]-P[T[:,0]],P[T[:,2]]-P[T[:,0]]),axis=1).sum()
def planes(q): # change against a straight-line guess from the two frames before, low and high bytes apart
    q=q.astype(np.int32); d=q.copy(); d[1]=q[1]-q[0]; d[2:]=q[2:]-2*q[1:-1]+q[:-2]; z=((d<<1)^(d>>31)).astype(np.uint16); return (z&255).astype(np.uint8).tobytes()+(z>>8).astype(np.uint8).tobytes()
def run(tag,T0,keep,gmax=9):
    T,g,P,Q=load(f'b{tag}.bin','s56.bin'); keep=[k for k in keep if k<len(g) and g[k]<=gmax]; P=P[keep]; Q=Q[keep]; g=g[keep]; P=P-P.mean((0,1)); 
    P=np.ascontiguousarray(P,np.float32); o=np.zeros((len(keep),P.shape[1]),np.float32); st=[]
    for k in range(len(keep)):
        N=nrm(P[k],T); A.ao(fp(P[k]),fp(N),P.shape[1],ip(np.ascontiguousarray(T,np.int32)),len(T),150,fp(o[k])); a=area(P[k],T); h=ConvexHull(P[k]).area; st.append([round(float(g[k]),4),round(float(a),4),round(float(h),4)])
    s=float(np.abs(P).max())*1.001; q=np.round(P/s*2047).astype(np.int32); oq=np.round(o*31).astype(np.int32)
    n=pack('t'+tag,planes(q.transpose(0,2,1))+planes(oq)); Pr=load(f'b{tag}.bin','s56.bin'); last=np.round((Pr[3][keep_last(tag,keep)]-Pr[2][keep].mean((0,1)))/s*2047).astype(np.int16); m=pack('i'+tag,last.T.astype('<i2').tobytes())
    print(tag,len(keep),n,m,[(x[0],round(x[1]/x[2],2)) for x in st]); return dict(tag=tag,T=T0,frames=len(keep),scale=s,stat=st)
keep_last=lambda tag,keep:keep[-1]
if __name__=='__main__':
    T=load('b08.bin','s56.bin')[0]; pack('faces',np.diff(T.astype(np.int32).ravel(),prepend=0).astype('<i4').view(np.uint8).reshape(-1,4).T.tobytes()); print('faces',os.path.getsize(OUT+'faces-packed.json'))
    K=[0,6,9,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28]; M=[]
    for tag,T0 in (('05',.05),('08',.08),('13',.13),('20',.20)):
        if os.path.exists(f'b{tag}.bin') and os.path.getsize(f'b{tag}.bin')>28*752000: M.append(run(tag,T0,K,2.051))
    json.dump(dict(nv=31362,nf=62720,sets=M),open(OUT+'brain.json','w'))
