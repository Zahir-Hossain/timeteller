// Fold a brain. A soft solid whose outer layer grows sideways and whose inside does not.
// Neo-Hookean energy W = mu/2 (Tr(FF')J^-2/3 - 3) + K/2 (J-1)^2, K = 5 mu, growth g(y) = 1 + a/(1+exp(10(y/T-1))): Tallinen et al., PNAS 2014.
// Linear tetrahedra, pressure averaged at nodes, damped explicit motion, vertex against triangle contact.
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include <omp.h>
typedef float f;
#define B 16
int NV,NF,NL,NN,NT; int*FA; f*X,*V,*Fo,*M,*vol0,*volc,*PJ; int*TE; f*DI,*NO,*DE,*V0; // surface verts, faces, layers, nodes, tets
static f shape(const f*u,int kind){ if(kind==0)return 1; // 1: a smooth lump the shape of an unborn brain: long, with a shallow valley down the middle
  f x=u[0],q=1.16f,b=.97f*(1-.10f*x),c=.88f; f r=1/sqrtf(x*x/(q*q)+u[1]*u[1]/(b*b)+u[2]*u[2]/(c*c)); f y=u[1]*r,z=u[2]*r; f top=1/(1+expf(-(z+.10f)/.13f)); r*=1-.135f*expf(-y*y/(2*.10f*.10f))*top; f bot=1/(1+expf((z+.50f)/.10f)); r*=1-.07f*bot;
  r*=1+.004f*(sinf(7*u[0]+3*u[1]+1)*sinf(5*u[1]-4*u[2])+sinf(6*u[2]+5*u[0]+2)*sinf(8*u[1]+u[0])); return r;} // tiny unevenness, under half a per cent, so left and right are not twins
int main(int c,char**a){ if(c<9){puts("surface.bin out T gmax kind time frames layersT");return 1;}
  FILE*fp=fopen(a[1],"rb"); int h[2]; fread(h,4,2,fp); NV=h[0];NF=h[1]; f*U=malloc(12L*NV); FA=malloc(12L*NF); fread(U,12,NV,fp); fread(FA,12,NF,fp); fclose(fp);
  f T=atof(a[3]),G=atof(a[4]); int kind=atoi(a[5]); f tt=atof(a[6]); int fr=atoi(a[7]); int nc=atoi(a[8]); f mu=1,K=5;
  // layers: nc through the skin, then growing thicker, down to 0.68 of the way in
  f L[64]; NL=0; f y=0,dy=T/nc; while(y<.68f){L[NL++]=y; if(NL>nc+2)dy*=1.33f; y+=dy;} L[NL++]=.68f; if(L[NL-1]-L[NL-2]<.4f*dy){L[NL-2]=.68f;NL--;}
  NN=NV*NL; NT=NF*(NL-1)*3; printf("verts %d layers %d nodes %d tets %d\n",NV,NL,NN,NT);
  X=malloc(12L*NN);V=calloc(NN,12);M=calloc(NN,4);vol0=calloc(NN,4);PJ=malloc(4L*NN);TE=malloc(16L*NT);DI=malloc(36L*NT);NO=malloc(12L*NT);DE=malloc(4L*NT);V0=malloc(4L*NT);
  f*S=malloc(12L*NV),*SN=calloc(NV,12); for(int i=0;i<NV;i++){f r=shape(U+3*i,kind);for(int k=0;k<3;k++)S[3*i+k]=U[3*i+k]*r;}
  #define TN(P,N,F) for(int t=0;t<NF;t++){int*q=FA+3*t;f e[3],g[3],n[3];for(int k=0;k<3;k++){e[k]=P[3*q[1]+k]-P[3*q[0]+k];g[k]=P[3*q[2]+k]-P[3*q[0]+k];}n[0]=e[1]*g[2]-e[2]*g[1];n[1]=e[2]*g[0]-e[0]*g[2];n[2]=e[0]*g[1]-e[1]*g[0];F}
  TN(S,SN,for(int j=0;j<3;j++)for(int k=0;k<3;k++)SN[3*q[j]+k]+=n[k];)
  for(int i=0;i<NV;i++){f*n=SN+3*i;f l=1/sqrtf(n[0]*n[0]+n[1]*n[1]+n[2]*n[2]);for(int k=0;k<3;k++)n[k]*=l;}
  // depth is measured straight in from the surface: a layer at depth y sits at y/(u.n) along the ray
  for(int l=0;l<NL;l++)for(int i=0;i<NV;i++){f r=sqrtf(S[3*i]*S[3*i]+S[3*i+1]*S[3*i+1]+S[3*i+2]*S[3*i+2]); f cs=U[3*i]*SN[3*i]+U[3*i+1]*SN[3*i+1]+U[3*i+2]*SN[3*i+2]; f d=L[l],D0=L[nc+1]; cs=fmaxf(cs,.7f); f in=d<=D0?d/cs:D0/cs+(.68f*r-D0/cs)*(d-D0)/(.68f-D0); f k1=1-in/r; for(int k=0;k<3;k++)X[3*(l*NV+i)+k]=S[3*i+k]*k1;}
  int*lay=malloc(4L*NT); int nt=0; for(int l=0;l<NL-1;l++)for(int t=0;t<NF;t++){int q[3]={FA[3*t],FA[3*t+1],FA[3*t+2]}; // split each wedge the same way on both sides: order by vertex number
      int o[3]={0,1,2}; int par=1; for(int i=0;i<2;i++)for(int j=0;j<2-i;j++)if(q[o[j]]>q[o[j+1]]){int s=o[j];o[j]=o[j+1];o[j+1]=s;par=-par;} int v0=q[o[0]],v1=q[o[1]],v2=q[o[2]]; int A=l*NV,C=(l+1)*NV; int w[3][4]={{A+v0,A+v1,A+v2,C+v2},{A+v0,A+v1,C+v1,C+v2},{A+v0,C+v0,C+v1,C+v2}};
      for(int z=0;z<3;z++){int*p=TE+4*nt; memcpy(p,w[z],16); f D[9]; for(int j=0;j<3;j++)for(int k=0;k<3;k++)D[3*k+j]=X[3*p[j+1]+k]-X[3*p[0]+k]; f det=D[0]*(D[4]*D[8]-D[5]*D[7])-D[1]*(D[3]*D[8]-D[5]*D[6])+D[2]*(D[3]*D[7]-D[4]*D[6]); if(det<0){int s=p[2];p[2]=p[3];p[3]=s; for(int j=0;j<3;j++)for(int k=0;k<3;k++)D[3*k+j]=X[3*p[j+1]+k]-X[3*p[0]+k]; det=-det;}
        if(det<1e-12f){puts("bad tet");return 1;} f*I=DI+9*nt,i=1/det; I[0]=(D[4]*D[8]-D[5]*D[7])*i;I[1]=(D[2]*D[7]-D[1]*D[8])*i;I[2]=(D[1]*D[5]-D[2]*D[4])*i;I[3]=(D[5]*D[6]-D[3]*D[8])*i;I[4]=(D[0]*D[8]-D[2]*D[6])*i;I[5]=(D[2]*D[3]-D[0]*D[5])*i;I[6]=(D[3]*D[7]-D[4]*D[6])*i;I[7]=(D[1]*D[6]-D[0]*D[7])*i;I[8]=(D[0]*D[4]-D[1]*D[3])*i;
        V0[nt]=det/6; f n[3]={0,0,0},dep=0; for(int j=0;j<4;j++){int s=p[j]%NV; dep+=L[p[j]/NV]/4; for(int k=0;k<3;k++)n[k]+=SN[3*s+k];} f ln=1/sqrtf(n[0]*n[0]+n[1]*n[1]+n[2]*n[2]); for(int k=0;k<3;k++)NO[3*nt+k]=n[k]*ln; DE[nt]=1/(1+expf(10*(dep/T-1))); lay[nt]=l; for(int j=0;j<4;j++)M[p[j]]+=V0[nt]/4; nt++;}}
  // hmin: smallest height of any tetrahedron, sets the time step
  f hm=1e9; for(int t=0;t<NT;t++){f*I=DI+9*t; f m=0; f s[3]={0,0,0}; for(int j=0;j<3;j++){f q=I[3*j]*I[3*j]+I[3*j+1]*I[3*j+1]+I[3*j+2]*I[3*j+2]; if(q>m)m=q; for(int k=0;k<3;k++)s[k]+=I[3*j+k];} f q=s[0]*s[0]+s[1]*s[1]+s[2]*s[2]; if(q>m)m=q; f hh=1/sqrtf(m); if(hh<hm)hm=hh;}
  f*MS=malloc(4L*NN); f dt=.42f*hm/sqrtf(K+4.f/3*mu); f gam=3; long ST=(long)(tt/dt); // mass scaling: heavier where the mesh is coarse does not matter for the resting shape
  for(int i=0;i<NN;i++)MS[i]=M[i]; printf("hmin %.4f dt %.2e steps %ld\n",hm,dt,ST);
  int th=omp_get_max_threads(); f**FT=malloc(sizeof(f*)*th),**VT=malloc(sizeof(f*)*th); for(int i=0;i<th;i++){FT[i]=malloc(12L*NN);VT[i]=malloc(4L*NN);} Fo=FT[0];
  f hc=.0f; {f A=0; TN(S,SN,A+=.5f*sqrtf(n[0]*n[0]+n[1]*n[1]+n[2]*n[2]);) hc=sqrtf(A/NF*2.3f)*.40f; printf("contact distance %.4f\n",hc);}
  int*pr=malloc(8L*4000000);int np=0; f*OLD=malloc(12L*NV); f*Vg=malloc(4L*NN);
  FILE*o=fopen(a[2],"wb"); int hd[4]={NV,fr+1,nc,0}; fwrite(hd,4,4,o); double t0=omp_get_wtime(); int bad=0;
  for(long s=0;s<=ST;s++){ f ph=s/(f)ST; f al=(G-1)*fminf(1,ph/.93f);
    if(s*(long)fr/ST!=(s-1)*(long)fr/ST||s==0){ f gg=1+al; fwrite(&gg,4,1,o); fwrite(X,12,NV,o); fwrite(X+3L*NV*nc,12,NV,o); f A=0; TN(X,SN,A+=.5f*sqrtf(n[0]*n[0]+n[1]*n[1]+n[2]*n[2]);) f ke=0; for(int i=0;i<NN;i++)ke+=M[i]*(V[3*i]*V[3*i]+V[3*i+1]*V[3*i+1]+V[3*i+2]*V[3*i+2])/2; printf("g %.3f area %.3f ke %.2e contacts %d inverted %d  %.0f s\n",gg,A,ke,np,bad,omp_get_wtime()-t0); fflush(stdout); if(!(ke<1e6))return 2; bad=0;}
    // contact list
    if(s%12==0){ f lo[3]={1e9,1e9,1e9},hi[3]={-1e9,-1e9,-1e9}; for(int i=0;i<NV;i++)for(int k=0;k<3;k++){lo[k]=fminf(lo[k],X[3*i+k]);hi[k]=fmaxf(hi[k],X[3*i+k]);} f cs=hc*3.0f; int n[3]; for(int k=0;k<3;k++)n[k]=(int)((hi[k]-lo[k])/cs)+1; long nc3=(long)n[0]*n[1]*n[2]; static int*hd_=0,*nx=0;static long cap=0; if(cap<nc3){hd_=realloc(hd_,4*nc3);cap=nc3;} if(!nx)nx=malloc(4L*NV); for(long i=0;i<nc3;i++)hd_[i]=-1;
      #define CI(p,k) ((int)((p[k]-lo[k])/cs))
      for(int i=0;i<NV;i++){f*p=X+3*i; long q=((long)CI(p,2)*n[1]+CI(p,1))*n[0]+CI(p,0); nx[i]=hd_[q]; hd_[q]=i;} np=0;
      for(int t=0;t<NF;t++){int*q=FA+3*t; f ce[3],rr=0; for(int k=0;k<3;k++)ce[k]=(X[3*q[0]+k]+X[3*q[1]+k]+X[3*q[2]+k])/3; for(int j=0;j<3;j++){f d=0;for(int k=0;k<3;k++)d+=(X[3*q[j]+k]-ce[k])*(X[3*q[j]+k]-ce[k]); rr=fmaxf(rr,d);} rr=sqrtf(rr)+hc*1.8f; int l0[3],h0[3]; for(int k=0;k<3;k++){l0[k]=(int)fmaxf(0,(ce[k]-rr-lo[k])/cs);h0[k]=(int)fminf(n[k]-1,(ce[k]+rr-lo[k])/cs);} f ux=U[3*q[0]],uy=U[3*q[0]+1],uz=U[3*q[0]+2];
        for(int zz=l0[2];zz<=h0[2];zz++)for(int yy=l0[1];yy<=h0[1];yy++)for(int xx=l0[0];xx<=h0[0];xx++)for(int i=hd_[((long)zz*n[1]+yy)*n[0]+xx];i>=0;i=nx[i]){ f d=0; for(int k=0;k<3;k++)d+=(X[3*i+k]-ce[k])*(X[3*i+k]-ce[k]); if(d>rr*rr)continue; f w=(U[3*i]-ux)*(U[3*i]-ux)+(U[3*i+1]-uy)*(U[3*i+1]-uy)+(U[3*i+2]-uz)*(U[3*i+2]-uz); if(w<9.f*hc*hc*2.2f)continue; if(np<4000000){pr[2*np]=i;pr[2*np+1]=t;np++;}}}
    }
    // nodal volume ratio
    #pragma omp parallel
    { int id=omp_get_thread_num(); f*W=VT[id],*W2=FT[id]; memset(W,0,4L*NN); memset(W2,0,4L*NN);
      #pragma omp for schedule(static)
      for(int t=0;t<NT;t++){int*p=TE+4*t; f*x0=X+3*p[0],*x1=X+3*p[1],*x2=X+3*p[2],*x3=X+3*p[3]; f a0=x1[0]-x0[0],a1=x1[1]-x0[1],a2=x1[2]-x0[2],b0=x2[0]-x0[0],b1=x2[1]-x0[1],b2=x2[2]-x0[2],c0=x3[0]-x0[0],c1=x3[1]-x0[1],c2=x3[2]-x0[2]; f v=(a0*(b1*c2-b2*c1)+a1*(b2*c0-b0*c2)+a2*(b0*c1-b1*c0))/6; f g=1+al*DE[t]; f w=V0[t]*g*g; for(int j=0;j<4;j++){W[p[j]]+=v;W2[p[j]]+=w;}}
      #pragma omp for schedule(static)
      for(int i=0;i<NN;i++){f v=0,w=0; for(int z=0;z<th;z++){v+=VT[z][i];w+=FT[z][i];} Vg[i]=K*(v/w-1);} }
    #pragma omp parallel
    { int id=omp_get_thread_num(); f*Fq=FT[id]; memset(Fq,0,12L*NN); int bb=0;
      #pragma omp for schedule(static)
      for(int t0_=0;t0_<NT;t0_+=B){ int m=NT-t0_<B?NT-t0_:B; f d[9][B],I[9][B],n[3][B],gi[B],pn[B],R[9][B]; for(int e=0;e<B;e++){int t=t0_+(e<m?e:0); int*p=TE+4*t; f*x0=X+3*p[0]; for(int j=0;j<3;j++)for(int k=0;k<3;k++)d[3*k+j][e]=X[3*p[j+1]+k]-x0[k]; for(int k=0;k<9;k++)I[k][e]=DI[9*t+k]; for(int k=0;k<3;k++)n[k][e]=NO[3*t+k]; gi[e]=1/(1+al*DE[t]); pn[e]=.25f*(Vg[p[0]]+Vg[p[1]]+Vg[p[2]]+Vg[p[3]]);}
        f inv[B];
        #pragma omp simd
        for(int e=0;e<B;e++){ // F, then take the growth out: Fe = F Ginv, Ginv = gi(1-nn)+nn
          f F0=d[0][e]*I[0][e]+d[1][e]*I[3][e]+d[2][e]*I[6][e],F1=d[0][e]*I[1][e]+d[1][e]*I[4][e]+d[2][e]*I[7][e],F2=d[0][e]*I[2][e]+d[1][e]*I[5][e]+d[2][e]*I[8][e];
          f F3=d[3][e]*I[0][e]+d[4][e]*I[3][e]+d[5][e]*I[6][e],F4=d[3][e]*I[1][e]+d[4][e]*I[4][e]+d[5][e]*I[7][e],F5=d[3][e]*I[2][e]+d[4][e]*I[5][e]+d[5][e]*I[8][e];
          f F6=d[6][e]*I[0][e]+d[7][e]*I[3][e]+d[8][e]*I[6][e],F7=d[6][e]*I[1][e]+d[7][e]*I[4][e]+d[8][e]*I[7][e],F8=d[6][e]*I[2][e]+d[7][e]*I[5][e]+d[8][e]*I[8][e];
          f nx=n[0][e],ny=n[1][e],nz=n[2][e],g=gi[e],q=1-g; f a0=(F0*nx+F1*ny+F2*nz)*q,a1=(F3*nx+F4*ny+F5*nz)*q,a2=(F6*nx+F7*ny+F8*nz)*q;
          F0=F0*g+a0*nx;F1=F1*g+a0*ny;F2=F2*g+a0*nz;F3=F3*g+a1*nx;F4=F4*g+a1*ny;F5=F5*g+a1*nz;F6=F6*g+a2*nx;F7=F7*g+a2*ny;F8=F8*g+a2*nz;
          f J=F0*(F4*F8-F5*F7)-F1*(F3*F8-F5*F6)+F2*(F3*F7-F4*F6); inv[e]=J; f Jc=J<.25f?.25f:J; f b00=F0*F0+F1*F1+F2*F2,b11=F3*F3+F4*F4+F5*F5,b22=F6*F6+F7*F7+F8*F8,b01=F0*F3+F1*F4+F2*F5,b02=F0*F6+F1*F7+F2*F8,b12=F3*F6+F4*F7+F5*F8; f tr=(b00+b11+b22)/3; f mm=mu*powf(Jc,-5.f/3); f pp=pn[e]; if(J<.25f)pp-=K*(.25f-J)*2;
          f s0=mm*(b00-tr)+pp,s1=mm*(b11-tr)+pp,s2=mm*(b22-tr)+pp,s3=mm*b01,s4=mm*b02,s5=mm*b12;
          // areas: (d2 x d3)/6 and so on
          #define CR(i,j,x,y,z) f x=(d[3+i][e]*d[6+j][e]-d[6+i][e]*d[3+j][e])/6,y=(d[6+i][e]*d[0+j][e]-d[0+i][e]*d[6+j][e])/6,z=(d[0+i][e]*d[3+j][e]-d[3+i][e]*d[0+j][e])/6;
          CR(1,2,x1,y1,z1) CR(2,0,x2,y2,z2) CR(0,1,x3,y3,z3)
          #define FR(o,x,y,z) R[o][e]=-(s0*x+s3*y+s4*z);R[o+1][e]=-(s3*x+s1*y+s5*z);R[o+2][e]=-(s4*x+s5*y+s2*z);
          FR(0,x1,y1,z1) FR(3,x2,y2,z2) FR(6,x3,y3,z3) }
        for(int e=0;e<m;e++){int*p=TE+4*(t0_+e); f*q0=Fq+3*p[0]; if(inv[e]<0)bb++; for(int j=0;j<3;j++){f*q=Fq+3*p[j+1]; for(int k=0;k<3;k++){q[k]+=R[3*j+k][e];q0[k]-=R[3*j+k][e];}}}}
      // contact: a vertex may not come closer than hc to the outside of a triangle
      #pragma omp for schedule(static)
      for(int z=0;z<np;z++){int i=pr[2*z];int*q=FA+3*pr[2*z+1]; f*p=X+3*i,*A=X+3*q[0],*Bb=X+3*q[1],*C=X+3*q[2]; f ab[3],ac[3],ap[3]; for(int k=0;k<3;k++){ab[k]=Bb[k]-A[k];ac[k]=C[k]-A[k];ap[k]=p[k]-A[k];} f d00=0,d01=0,d11=0,d20=0,d21=0; for(int k=0;k<3;k++){d00+=ab[k]*ab[k];d01+=ab[k]*ac[k];d11+=ac[k]*ac[k];d20+=ap[k]*ab[k];d21+=ap[k]*ac[k];} f de=d00*d11-d01*d01; if(de<1e-14f)continue; f v=(d11*d20-d01*d21)/de,w=(d00*d21-d01*d20)/de; v=fmaxf(0,v);w=fmaxf(0,w); f sm=v+w; if(sm>1){v/=sm;w/=sm;} f u=1-v-w; f r[3],n[3]={ab[1]*ac[2]-ab[2]*ac[1],ab[2]*ac[0]-ab[0]*ac[2],ab[0]*ac[1]-ab[1]*ac[0]}; f nl=1/sqrtf(n[0]*n[0]+n[1]*n[1]+n[2]*n[2]); f sd=0,d2=0; for(int k=0;k<3;k++){r[k]=ap[k]-v*ab[k]-w*ac[k];d2+=r[k]*r[k];sd+=r[k]*n[k]*nl;} f d=sqrtf(d2); if(d>hc)continue; f dir[3],gap; if(sd>=0&&d>1e-7f){gap=d;for(int k=0;k<3;k++)dir[k]=r[k]/d;}else{gap=sd;for(int k=0;k<3;k++)dir[k]=n[k]*nl;} if(sd<-.6f*hc)continue; f ar=.5f/nl; f P=2.2f*K*ar*(hc-gap)/hc*.5f; for(int k=0;k<3;k++){f x=P*dir[k]; Fq[3*i+k]+=x; Fq[3*q[0]+k]-=u*x;Fq[3*q[1]+k]-=v*x;Fq[3*q[2]+k]-=w*x;}}
      #pragma omp critical
      bad+=bb;
      #pragma omp barrier
      #pragma omp for schedule(static)
      for(int i=0;i<NN;i++){f im=dt/M[i]; for(int k=0;k<3;k++){f q=0; for(int z=0;z<th;z++)q+=FT[z][3*i+k]; f v=(V[3*i+k]+q*im)*(1-gam*dt); f vm=.25f*hm/dt; if(v>vm)v=vm;if(v<-vm)v=-vm; V[3*i+k]=v; X[3*i+k]+=v*dt;}}
    }
  }
  fclose(o); return 0;}
