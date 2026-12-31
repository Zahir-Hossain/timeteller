# Wiring and shapes of all 302 neurons of the worm, from the OpenWorm project's c302 package (MIT licence):
# pip download c302 --no-deps, unzip it, then: python3 n3_export.py <folder with the unzipped c302>
import pandas as pd,numpy as np,glob,json,sys,zlib,base64,os
import xml.etree.ElementTree as ET
R=sys.argv[1]; out=os.path.join(os.path.dirname(os.path.abspath(__file__)),'../wake-the-worm/data')
C=pd.ExcelFile(R+'/data/CElegansNeuronTables.xls').parse('Connectome'); C.columns=['a','b','t','n','nt']; C=C.apply(lambda c:c.str.strip() if c.dtype!='int64' else c)
ns='{http://www.neuroml.org/schema/neuroml2}'; cells={}
for f in sorted(glob.glob(R+'/NeuroML2/*.cell.nml')):
    c=ET.parse(f).getroot().find(ns+'cell')
    if c.get('id')=='MDL08': continue            # a muscle
    D={};S=[]
    for s in c.find(ns+'morphology').findall(ns+'segment'):
        g=lambda e:[float(e.get(k)) for k in ('x','y','z','diameter')]
        d=g(s.find(ns+'distal')); p=s.find(ns+'parent'); q=s.find(ns+'proximal'); a=g(q) if q is not None else D[p.get('segment')]; D[s.get('id')]=d; S.append(a+d)
    cells[c.get('id')]=S
N=sorted(cells); ix={n:i for i,n in enumerate(N)}; assert set(C.a)|set(C.b)<=set(N)
A=np.array([[ix[n]]+s for n in N for s in cells[n]]); print(len(N),'neurons',len(A),'pieces')
y=A[:,[2,6]].ravel(); z=A[:,[3,7]].ravel(); x=A[:,[1,5]].ravel(); lo,hi=y.min(),y.max(); B=np.linspace(lo,hi,33); mid=[];rad=[]
for a,b in zip(B[:-1],B[1:]):
    m=(y>=a)&(y<=b); mid.append(((z[m].max()+z[m].min())/2,(z[m].max()-z[m].min())/2,(x[m].max()+x[m].min())/2,(x[m].max()-x[m].min())/2))
mid=np.array(mid)
if '-v' in sys.argv: print(np.round(mid,1).tolist(),lo,hi)
# middle line of the body, smoothed, taken out so that the worm starts straight
bc=(B[:-1]+B[1:])/2; w=np.array([1,2,3,2,1.])/9; pad=lambda v:np.convolve(np.pad(v,2,mode='edge'),w,'valid'); mz,mx=pad(mid[:,0]),pad(mid[:,2]); L=hi-lo
rz=pad(np.maximum(mid[:,1],mid[:,3])); 
def tr(P): return np.stack([(P[:,1]-lo)/L,(P[:,2]-np.interp(P[:,1],bc,mz))/L,(P[:,0]-np.interp(P[:,1],bc,mx))/L],1)
a,b=tr(A[:,1:4]),tr(A[:,5:8]); q=np.round(np.concatenate([a,b],1)*np.array([60000,400000,400000]*2)).astype(np.int32); q[:,[0,3]]-=30000; assert abs(q).max()<32768
buf=q.astype('<i2').tobytes()+A[:,0].astype('<u2').tobytes()+np.clip(np.round((A[:,4]+A[:,8])/2*20),1,255).astype('u1').tobytes()
json.dump([base64.b64encode(zlib.compress(buf,9)).decode()],open(out+'/shapes-packed.json','w'))
gap={};syn={}
for r in C.itertuples(index=False):
    a_,b_=ix[r.a],ix[r.b]
    if r.t=='GapJunction':
        if a_!=b_: k=(min(a_,b_),max(a_,b_)); gap[k]=max(gap.get(k,0),r.n)
    else: syn[(a_,b_)]=syn.get((a_,b_),0)+r.n
gaba=sorted({ix[r.a] for r in C.itertuples(index=False) if r.t=='Send' and r.nt=='GABA'})
soma=[[round(float(v),4) for v in tr(np.array([cells[n][0][:3]]))[0]]+[round(cells[n][0][3],1)] for n in N]
json.dump({'names':N,'n':len(A),'gap':[[*k,int(v)] for k,v in gap.items()],'syn':[[*k,int(v)] for k,v in syn.items()],'gaba':gaba,'soma':soma,'radius':[round(float(v/L),4) for v in rz]},open(out+'/wires.json','w'),separators=(',',':'))
print('gap pairs',len(gap),'synapse pairs',len(syn),'contacts',sum(syn.values()),'gaba',len(gaba)); print({f:os.path.getsize(out+'/'+f) for f in os.listdir(out)})
