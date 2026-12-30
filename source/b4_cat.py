"""The cat's body: a solid made of smooth blobs, cut into a surface to look at and a set of masses to weigh."""
import numpy as np, json, zlib
from skimage.measure import marching_cubes
import fast_simplification as fs
def smin(a,b,k): h=np.clip(.5+.5*(b-a)/k,0,1); return b*(1-h)+a*h-k*h*(1-h)
def cone(p,a,b,ra,rb):
    a,b=np.array(a,float),np.array(b,float); ab=b-a; t=np.clip(((p-a)@ab)/(ab@ab),0,1); return np.linalg.norm(p-(a+t[...,None]*ab),axis=-1)-(ra+(rb-ra)*t)
def ell(p,c,r): q=(p-np.array(c))/np.array(r); k0=np.linalg.norm(q,axis=-1); k1=np.linalg.norm(q/np.array(r),axis=-1); return k0*(k0-1)/np.maximum(k1,1e-9)
def body(p):
    m=p.copy(); m[...,1]=np.abs(m[...,1])                      # left and right are mirror images
    d=ell(p,(.095,0,-.004),(.105,.053,.064)); d=smin(d,ell(p,(-.02,0,-.002),(.13,.047,.053)),.03); d=smin(d,ell(p,(-.135,0,.004),(.085,.051,.058)),.03)
    d=smin(d,cone(p,(.155,0,.02),(.228,0,.072),.043,.031),.03)  # neck
    h=ell(p,(.252,0,.092),(.044,.040,.037)); h=smin(h,ell(m,(.268,.017,.080),(.022,.020,.018)),.012); h=smin(h,ell(p,(.291,0,.078),(.017,.017,.0125)),.012)
    ear=cone(m,(.236,.024,.118),(.231,.032,.154),.0165,.0025); thin=np.abs((m-np.array([.2335,.028,.136]))@np.array([.93,.18,.18]))-.0065; ear=np.maximum(ear,thin); h=smin(h,ear,.008); d=smin(d,h,.02)
    f=smin(cone(m,(.118,.032,-.02),(.098,.043,-.100),.033,.0165),cone(m,(.098,.043,-.100),(.108,.040,-.186),.0155,.0095),.012); f=smin(f,ell(m,(.117,.040,-.198),(.0185,.0125,.0095)),.009)
    r=smin(cone(m,(-.142,.034,-.006),(-.100,.050,-.088),.041,.022),cone(m,(-.100,.050,-.088),(-.178,.046,-.140),.0195,.0095),.012); r=smin(r,cone(m,(-.178,.046,-.140),(-.160,.045,-.192),.0092,.0088),.008); r=smin(r,ell(m,(-.148,.045,-.199),(.020,.0125,.0095)),.008)
    d=smin(d,f,.018); d=smin(d,r,.02)
    T=[(-.205,0,.030),(-.255,0,.022),(-.305,0,.006),(-.355,0,-.004),(-.405,0,.004),(-.45,0,.026)]; t=cone(p,T[0],T[1],.0125,.0116)
    for i in range(1,5): t=smin(t,cone(p,T[i],T[i+1],.0125-.0009*i,.0116-.0009*i),.014)
    return smin(d,t,.016)
s=.0027; lo=np.array([-.475,-.085,-.222]); hi=np.array([.325,.085,.172]); ax=[np.arange(lo[i],hi[i],s) for i in range(3)]; G=np.stack(np.meshgrid(*ax,indexing='ij'),-1); D=body(G)
V,F,_,_=marching_cubes(D,0,spacing=(s,)*3); V+=lo; V=V.astype(np.float32); F=F.astype(np.int32); V,F=fs.simplify(V,F,target_reduction=1-34000/len(F)); print('surface',len(V),len(F))
e=1e-3; N=np.stack([body(V+np.eye(3)[i]*e)-body(V-np.eye(3)[i]*e) for i in range(3)],1); N/=np.linalg.norm(N,axis=1,keepdims=True)
# masses: a regular lattice of points inside the solid, equal weight
q=.0125; g=np.stack(np.meshgrid(*[np.arange(lo[i]+q/2,hi[i],q) for i in range(3)],indexing='ij'),-1).reshape(-1,3); inside=g[body(g)<-.0005]; g2=np.stack(np.meshgrid(np.arange(-.47,-.2,.0125),[0.],np.arange(-.02,.05,.006),indexing='ij'),-1).reshape(-1,3)
print('mass points',len(inside),'com',inside.mean(0).round(4),'litres',(D<0).sum()*s**3*1000)
# winding: outward normals
a,b,c=V[F[:,0]],V[F[:,1]],V[F[:,2]]; flip=np.einsum('ij,ij->i',np.cross(b-a,c-a),N[F[:,0]])<0; F[flip]=F[flip][:,::-1]
blob=b'';man={'nv':len(V),'nf':len(F),'nm':len(inside),'parts':{}}
for k,x in dict(v=np.round(V*50000).astype('<i2'),n=np.round(N*127).astype(np.int8),f=F.astype('<u2') if len(V)<65536 else F.astype('<u4'),m=np.round(inside*50000).astype('<i2')).items(): z=zlib.compress(x.tobytes(),9); man['parts'][k]=[len(blob),len(z)]; blob+=z
open('falling-cat/data/cat.bin','wb').write(blob); json.dump(man,open('falling-cat/data/cat.json','w')); print(len(blob)/1e3,'KB',man)
