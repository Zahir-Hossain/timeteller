// Capture the OBJECT each chapter draws, with the page's own overlays hidden.
// timeteller/visual-language.md rule 9: "The overlays are part of the ink.
// Hide them, or read the GL buffer, which never contains them."
const { chromium } = require('playwright');
const OUT=process.env.OUT||'/tmp/posters';
const http=require('http'), fs=require('fs'), path=require('path');
const ROOT=process.env.ROOT||require('path').resolve(__dirname,'..','..');
function serve(d){return new Promise(r=>{const s=http.createServer((q,p)=>{
 let u=decodeURIComponent(q.url.split('?')[0]); if(u.endsWith('/'))u+='index.html';
 fs.readFile(path.join(d,u),(e,b)=>{if(e){p.statusCode=404;p.end('x');return;}
   p.setHeader('Content-Type','text/html');p.end(b);});});
 s.listen(0,'127.0.0.1',()=>r({server:s,port:s.address().port}));});}
(async()=>{
const {server,port}=await serve(ROOT);
const br=await chromium.launch({args:['--use-gl=swiftshader','--enable-unsafe-swiftshader']});
const CHAPTERS=process.argv.slice(2).length ? process.argv.slice(2)
  : fs.readdirSync(path.join(ROOT,'chapters'),{withFileTypes:true})
      .filter(d=>d.isDirectory()&&fs.existsSync(path.join(ROOT,'chapters',d.name,'index.html')))
      .map(d=>d.name);
fs.mkdirSync(OUT,{recursive:true});
for(const ch of CHAPTERS){
  const ctx=await br.newContext({viewport:{width:1600,height:1000},deviceScaleFactor:1});
  const pg=await ctx.newPage();
  try{
    await pg.goto(`http://127.0.0.1:${port}/chapters/${ch}/index.html`,{waitUntil:'load',timeout:90000});
    for(let i=0;i<24;i++){
      const ready=await pg.evaluate(()=>{const c=document.querySelector('canvas');
        if(!c)return false; const r=c.getBoundingClientRect(); return r.width>200&&r.height>150;});
      if(ready) break; await pg.waitForTimeout(2000);
    }
    await pg.waitForTimeout(9000);
    const box=await pg.evaluate(()=>{
      const c=document.querySelector('canvas'); if(!c) return null;
      const cr=c.getBoundingClientRect();
      // Hide anything that overlaps the canvas and is not the canvas or an
      // ancestor of it: cards, legends, readouts, scrubbers, compasses.
      const keep=new Set(); for(let n=c;n;n=n.parentElement) keep.add(n);
      document.querySelectorAll('body *').forEach(el=>{
        if(keep.has(el)||el.contains(c)) return;
        const r=el.getBoundingClientRect();
        if(r.width<2||r.height<2) return;
        const hit=!(r.right<cr.left||r.left>cr.right||r.bottom<cr.top||r.top>cr.bottom);
        if(hit) el.style.visibility='hidden';
      });
      return {x:Math.max(0,cr.x),y:Math.max(0,cr.y),w:cr.width,h:cr.height};
    });
    await pg.waitForTimeout(600);
    const clip = box && box.w>200
      ? {x:Math.round(box.x),y:Math.round(box.y),
         width:Math.round(Math.min(box.w,1600-box.x)),
         height:Math.round(Math.min(box.h,1000-box.y))}
      : {x:0,y:0,width:1600,height:1000};
    await pg.screenshot({path:path.join(OUT,`${ch}.png`), clip});
    console.log(`${ch}: clip ${clip.width}x${clip.height}`);
  }catch(e){ console.log(`${ch}: FAILED ${e.message.slice(0,80)}`); }
  await ctx.close();
}
server.close(); await br.close();
})().catch(e=>{console.error('HARNESS',e.message);process.exit(2)});
