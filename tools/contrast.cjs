const { chromium } = require('playwright');
const http=require('http'), fs=require('fs'), path=require('path');
const ROOT=process.env.ROOT||require('path').resolve(__dirname,'..');
function serve(d){return new Promise(r=>{const s=http.createServer((q,p)=>{
 const f=path.join(d,q.url==='/'?'index.html':q.url.split('?')[0]);
 fs.readFile(f,(e,b)=>{if(e){p.statusCode=404;p.end('x');return;}p.setHeader('Content-Type','text/html');p.end(b);});});
 s.listen(0,'127.0.0.1',()=>r({server:s,port:s.address().port}));});}
(async()=>{
const {server,port}=await serve(ROOT);
const br=await chromium.launch();
let bad=0;
for(const [w,h,tag] of [[1440,1000,'1440px'],[390,844,'390px']]){
  const ctx=await br.newContext({viewport:{width:w,height:h},deviceScaleFactor:2});
  const pg=await ctx.newPage();
  await pg.route('**gibs.earthdata.nasa.gov/**', r=>r.abort());
  await pg.goto('http://127.0.0.1:'+port+'/index.html');
  await pg.waitForTimeout(2500);
  const a=await pg.evaluate(()=>{
    const cv=document.createElement('canvas');cv.width=cv.height=1;
    const cx=cv.getContext('2d',{willReadFrequently:true});
    const px=c=>{cx.clearRect(0,0,1,1);cx.fillStyle='#000';cx.fillRect(0,0,1,1);cx.fillStyle=c;cx.fillRect(0,0,1,1);
      const d=cx.getImageData(0,0,1,1).data;return[d[0],d[1],d[2],d[3]/255];};
    const lum=r=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
      return 0.2126*f(r[0])+0.7152*f(r[1])+0.0722*f(r[2]);};
    const bgOf=el=>{let n=el;while(n&&n!==document.documentElement){const p=px(getComputedStyle(n).backgroundColor);
      if(p[3]>0.95)return p;n=n.parentElement;}return px(getComputedStyle(document.body).backgroundColor);};
    const out=[];const skip=[];let measured=0;
    document.querySelectorAll('body *').forEach(el=>{
      if(el.closest('.grid')||el.closest('textarea'))return;
      if(el.closest('.divider')){skip.push('divider glyph on pseudo-element circle');return;}
      for(const n of el.childNodes){ if(n.nodeType!==3)continue;
        const t=n.nodeValue.trim(); if(!t)continue;
        const r=el.getBoundingClientRect(); if(r.width<1||r.height<1)continue;
        const cs=getComputedStyle(el);
        if(cs.visibility==='hidden'||cs.display==='none'||Number(cs.opacity)<0.95)continue;
        measured++;
        const fg=px(cs.color),bg=bgOf(el);
        const L1=lum(fg),L2=lum(bg);
        const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
        const size=parseFloat(cs.fontSize),bold=Number(cs.fontWeight)>=700;
        const need=(size>=24||(size>=18.66&&bold))?3:4.5;
        if(ratio<need)out.push({t:t.slice(0,40),ratio:+ratio.toFixed(2),need,size,
          fg:cs.color,bg:'rgb('+bg[0]+','+bg[1]+','+bg[2]+')'});
        break; }});
    return {measured,fails:out,skipped:[...new Set(skip)]};
  });
  console.log(`${tag}: measured ${a.measured} text nodes, ${a.fails.length} below AA, ${a.skipped.length} excluded (${a.skipped.join('; ')})`);
  a.fails.forEach(f=>console.log('   '+JSON.stringify(f)));
  if(a.measured<60){console.log('   MEASURED TOO LITTLE — treat as BROKEN');bad++;}
  bad+=a.fails.length;
  await ctx.close();
}
server.close();await br.close();
process.exit(bad?1:0);
})().catch(e=>{console.error('ERR',e);process.exit(2);});
