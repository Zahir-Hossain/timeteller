// How much sky each point of the surface can see: look at the shape from many directions and count.
#include <math.h>
#include <stdlib.h>
#include <string.h>
#define S 420
void ao(const float*P,const float*N,int nv,const int*T,int nt,int nd,float*o){ float*W=calloc(nv,4); memset(o,0,4L*nv);
 #pragma omp parallel
 { float*Z=malloc(4*S*S),*q=malloc(12L*nv);float*a_=calloc(nv,4),*w_=calloc(nv,4);
 #pragma omp for schedule(dynamic,1)
 for(int d=0;d<nd;d++){ float z=1-2*(d+.5f)/nd,r=sqrtf(1-z*z),a=d*2.39996323f; float D[3]={r*cosf(a),r*sinf(a),z},U[3],V[3]; float h[3]={0,0,0}; h[fabsf(D[0])<.6f?0:1]=1; U[0]=h[1]*D[2]-h[2]*D[1];U[1]=h[2]*D[0]-h[0]*D[2];U[2]=h[0]*D[1]-h[1]*D[0]; float l=1/sqrtf(U[0]*U[0]+U[1]*U[1]+U[2]*U[2]); for(int k=0;k<3;k++)U[k]*=l; V[0]=D[1]*U[2]-D[2]*U[1];V[1]=D[2]*U[0]-D[0]*U[2];V[2]=D[0]*U[1]-D[1]*U[0];
  float sc=S/4.2f; for(int i=0;i<nv;i++){const float*p=P+3*i; q[3*i]=(p[0]*U[0]+p[1]*U[1]+p[2]*U[2])*sc+S/2;q[3*i+1]=(p[0]*V[0]+p[1]*V[1]+p[2]*V[2])*sc+S/2;q[3*i+2]=p[0]*D[0]+p[1]*D[1]+p[2]*D[2];}
  for(int i=0;i<S*S;i++)Z[i]=-1e9; for(int t=0;t<nt;t++){float*A=q+3*T[3*t],*B=q+3*T[3*t+1],*C=q+3*T[3*t+2]; float ar=(B[0]-A[0])*(C[1]-A[1])-(B[1]-A[1])*(C[0]-A[0]); if(fabsf(ar)<1e-9f)continue; int x0=floorf(fminf(A[0],fminf(B[0],C[0]))),x1=ceilf(fmaxf(A[0],fmaxf(B[0],C[0]))),y0=floorf(fminf(A[1],fminf(B[1],C[1]))),y1=ceilf(fmaxf(A[1],fmaxf(B[1],C[1]))); for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){if(x<0||y<0||x>=S||y>=S)continue; float px=x+.5f,py=y+.5f; float w1=((px-A[0])*(C[1]-A[1])-(py-A[1])*(C[0]-A[0]))/ar,w2=((B[0]-A[0])*(py-A[1])-(B[1]-A[1])*(px-A[0]))/ar; if(w1<-.01f||w2<-.01f||w1+w2>1.01f)continue; float zz=A[2]+w1*(B[2]-A[2])+w2*(C[2]-A[2]); if(zz>Z[y*S+x])Z[y*S+x]=zz;}}
  for(int i=0;i<nv;i++){float c=N[3*i]*D[0]+N[3*i+1]*D[1]+N[3*i+2]*D[2]; if(c<.05f)continue; int x=q[3*i],y=q[3*i+1]; if(x<0||y<0||x>=S||y>=S)continue; w_[i]+=c; float gap=Z[y*S+x]-q[3*i+2]; float bias=.012f+.012f*sqrtf(1-c*c)/c; if(gap<bias)a_[i]+=c;}}
 #pragma omp critical
 for(int i=0;i<nv;i++){o[i]+=a_[i];W[i]+=w_[i];}
 }
 for(int i=0;i<nv;i++)o[i]/=W[i]+1e-6f; free(W);}
