# The solver against a case with a near-exact answer: a perfect ball whose skin grows a little, before any fold. Then it is a problem in one line from centre to surface.
import numpy as np
from scipy.optimize import minimize
def line(T,G,a=.32,n=400,mu=1,K=5):
    R=np.linspace(a,1,n); h=np.diff(R); m=(R[1:]+R[:-1])/2; g=1+(G-1)/(1+np.exp(10*((1-m)/T-1)))
    def E(r):
        d=np.diff(r)/h; t=(r[1:]+r[:-1])/2/(m*g); J=d*t*t; J=np.maximum(J,1e-6); I=d*d+2*t*t; W=mu/2*(I*J**(-2/3)-3)+K/2*(J-1)**2; w=g*g*m*m*h
        dJd=t*t; dJt=2*d*t; Wd=mu/2*(2*d*J**(-2/3)-2/3*I*J**(-5/3)*dJd)+K*(J-1)*dJd; Wt=mu/2*(4*t*J**(-2/3)-2/3*I*J**(-5/3)*dJt)+K*(J-1)*dJt
        q=np.zeros(n); q[1:]+=w*Wd/h; q[:-1]-=w*Wd/h; z=w*Wt/(2*m*g); q[1:]+=z; q[:-1]+=z; return (W*w).sum()*n,q*n
    s=minimize(E,R*1.05,jac=True,method='L-BFGS-B',options=dict(maxiter=20000,maxfun=40000,ftol=1e-15,gtol=1e-9)); return s.x
if __name__=='__main__':
    from see import load
    T,g,P,Q=load('ball.bin','s28.bin'); A=lambda p:.5*np.linalg.norm(np.cross(p[T[:,1]]-p[T[:,0]],p[T[:,2]]-p[T[:,0]]),axis=1).sum()
    for k in (3,6): x=line(.20,float(g[k])); f=(A(P[k])/A(P[0]))**.5; q=(A(Q[k])/A(P[0]))**.5; R=np.linspace(.32,1,400); print('growth %.3f: surface at %.4f, line solution %.4f, off by %.2f%%; under the skin %.4f against %.4f'%(g[k],f,x[-1],(f/x[-1]-1)*100,q,np.interp(.8,R,x)))
