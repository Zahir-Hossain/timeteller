"""Packs parts of the ZAPBench recording for the page. Nothing is modelled: each value is one neuron's
fluorescence change at one moment, less that neuron's own resting level, in steps of 0.05."""
import numpy as np, json, zlib
A=np.load('data/traces.npy',mmap_mode='r'); P=np.load('data/pos.npy'); S=np.load('data/stim.npy'); base=np.load('data/base.npy')
order=np.array(json.load(open('data/sort.json'))); N=len(order); O='whole-brain/data/'
off=dict(gain=0,flash=2422,turning=3735,dark=7279)
t9,t10,t11=S[3735:5047,9],S[3735:5047,10],S[3735:5047,11]
ch=[0]+[int(i)+1 for i in np.nonzero(np.abs(np.diff(t10))+np.abs(np.diff(t11))+np.abs(np.diff(t9)))[0]]; print('turning blocks',[(c,t9[c],t10[c],t11[c]) for c in ch[:14]])
tu=np.asarray(A[3735:5047])-base
# mean response to each direction, first 2 frames of a block skipped while the dye catches up
def resp(mask):
    m=mask.copy(); m[2:]&=mask[:-2]; m[:2]=False; return tu[m].mean(0)
mv=t9>.5; still=resp(~mv); R={k:resp(v)-still for k,v in dict(left=mv&(t10>.5),right=mv&(t10<-.5),fwd=mv&(t11>.5),back=mv&(t11<-.5)).items()}
M=np.stack([R['left'],R['right'],R['fwd'],R['back']],1); best=M.argmax(1); top=np.sort(M,1); sel=(top[:,3]-np.clip(top[:,:3].mean(1),0,None))
pref=np.where((top[:,3]>.06)&(sel>.03),best+1,0); mx=[float(x[hb0].min())] if 0 else None
print('prefer none,L,R,F,B',np.bincount(pref,minlength=5))
x,y=P[:,0],P[:,1]; mid=np.median(x); hb=y<-60
for n,m in dict(left=mv&(t10>.5),right=mv&(t10<-.5),forward=mv&(t11>.5),back=mv&(t11<-.5),still=~mv).items():
    a=tu[m].mean(0); on=a>.25; print(n,'hindbrain cells active, left side',int((on&hb&(x<-6)).sum()),'right side',int((on&hb&(x>-6)).sum()))
segs=[('turning',3735,262),('flash',2422,131),('gain',0,131),('dark',7279,131)]; man={'n':N,'dt':.914,'segs':[]}; fr=[]
for k,a,n in segs:
    fr+=range(a,a+n); s=S[a:a+n]
    if k=='turning': st=[0 if g<.5 else 1 if u>.5 else 2 if u<-.5 else 3 if v>.5 else 4 for g,u,v in s[:,9:12]]
    elif k=='flash': st=[5 if v>0 else 6 for v in s[:,4]]
    elif k=='gain': st=[3]*n
    else: st=[7]*n
    man['segs'].append(dict(key=k,from_=len(fr)-n,n=n,state=''.join(map(str,st))))
X=np.asarray(A[np.array(fr)])[:,order]-base[order]; q=np.clip(np.where(X<.08,0,np.round(X/.05)),0,31).astype(np.uint8); print('active share',(q>0).mean().round(3))
z=zlib.compress(q.T.tobytes(),9); open(O+'activity.bin','wb').write(z)
c=(P[order]-[(np.percentile(x,1)+np.percentile(x,99))/2,(y.min()+y.max())/2,0]); print('extent um',np.ptp(c,axis=0).round())
p16=np.round(c*20).astype('<i2'); b=p16.tobytes()+pref[order].astype(np.uint8).tobytes(); z2=zlib.compress(b,9); open(O+'cells.bin','wb').write(z2)
man['sizes']=[len(z),len(z2)]; man['pref']=np.bincount(pref,minlength=5).tolist(); json.dump(man,open(O+'brain.json','w')); print(len(z)/1e6,len(z2)/1e6,q.shape)
