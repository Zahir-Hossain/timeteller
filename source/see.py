import numpy as np,cv2,sys
def load(fn,surf):
    h=np.fromfile(surf,np.int32,2);T=np.fromfile(surf,np.int32,offset=8+12*h[0]).reshape(-1,3); d=np.fromfile(fn,np.int32,4); nv,n=d[0],d[1]; r=np.fromfile(fn,np.float32,offset=16); r=r[:len(r)//(1+6*nv)*(1+6*nv)].reshape(-1,1+6*nv); return T,r[:,0],r[:,1:1+3*nv].reshape(-1,nv,3),r[:,1+3*nv:].reshape(-1,nv,3)
def draw(P,T,R,S=520,sc=150):
    Q=P@R.T; n=np.cross(Q[T[:,1]]-Q[T[:,0]],Q[T[:,2]]-Q[T[:,0]]); n/=np.linalg.norm(n,axis=1)[:,None]+1e-9; ok=np.where(n[:,2]>0)[0]; ok=ok[np.argsort(Q[T[ok]].mean(1)[:,2])]; L=np.array([.4,.5,.77]); c=np.clip(n@L,0,1)*.85+.12; I=np.zeros((S,S,3),np.uint8); p=np.round((Q[:,:2]*[1,-1]*sc+S/2)*16).astype(np.int32)
    for t in ok: v=int(255*c[t]); cv2.fillConvexPoly(I,p[T[t]],(v,v,v),cv2.LINE_AA,4)
    return I
top=np.array([[0,-1,0],[1,0,0],[0,0,1.]]); side=np.array([[1,0,0],[0,0,1],[0,-1,0.]]); a=.5; ob=np.array([[np.cos(.6),np.sin(.6),0],[-np.sin(.6)*np.sin(a),np.cos(.6)*np.sin(a),np.cos(a)],[np.sin(.6)*np.cos(a),-np.cos(.6)*np.cos(a),np.sin(a)]])
if __name__=='__main__':
    T,g,P,Q=load(sys.argv[1],sys.argv[2]); fr=[int(x) for x in sys.argv[4].split(',')]; cv2.imwrite(sys.argv[3],np.vstack([np.hstack([draw(P[k],T,R) for R in (top,side,ob)]) for k in fr])); print(g[fr])
    # slice through the middle: outer and inner outlines
