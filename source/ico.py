import numpy as np,sys
def ico(n):
    p=(1+5**.5)/2; V=np.array([[-1,p,0],[1,p,0],[-1,-p,0],[1,-p,0],[0,-1,p],[0,1,p],[0,-1,-p],[0,1,-p],[p,0,-1],[p,0,1],[-p,0,-1],[-p,0,1]],float); V/=np.linalg.norm(V[0])
    F=[[0,11,5],[0,5,1],[0,1,7],[0,7,10],[0,10,11],[1,5,9],[5,11,4],[11,10,2],[10,7,6],[7,1,8],[3,9,4],[3,4,2],[3,2,6],[3,6,8],[3,8,9],[4,9,5],[2,4,11],[6,2,10],[8,6,7],[9,8,1]]
    key={};P=[];T=[]
    def add(q):
        k=tuple(np.round(q,7)); 
        if k not in key: key[k]=len(P);P.append(q)
        return key[k]
    for a,b,c in F:
        A,B,C=V[a],V[b],V[c]; om=np.arccos(A@B); ix={}
        def sl(p,q,t): w=np.arccos(np.clip(p@q,-1,1)); return p if w<1e-9 else (np.sin((1-t)*w)*p+np.sin(t*w)*q)/np.sin(w)
        for i in range(n+1):
            l,r=sl(A,B,i/n),sl(A,C,i/n)
            for j in range(i+1): q=sl(l,r,j/i) if i else A; ix[i,j]=add(q/np.linalg.norm(q)+0.0)
        for i in range(n):
            for j in range(i+1):
                T.append([ix[i,j],ix[i+1,j],ix[i+1,j+1]])
                if j<i: T.append([ix[i,j],ix[i+1,j+1],ix[i,j+1]])
    P=np.array(P);T=np.array(T); m=np.einsum('ij,ij->i',np.cross(P[T[:,1]]-P[T[:,0]],P[T[:,2]]-P[T[:,0]]),P[T[:,0]]); T[m<0]=T[m<0][:,[0,2,1]]; return P,T
if __name__=='__main__':
    n=int(sys.argv[1]);P,T=ico(n);print(len(P),len(T)); g=np.random.default_rng(3); 
    # turn it so the twelve five-sided corners sit nowhere special
    q,_=np.linalg.qr(g.normal(size=(3,3))); q*=np.sign(np.linalg.det(q)); P=P@q.T
    with open(sys.argv[2],'wb') as f: np.array([len(P),len(T)],np.int32).tofile(f);P.astype(np.float32).tofile(f);T.astype(np.int32).tofile(f)
