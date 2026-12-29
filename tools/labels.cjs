// Pane-label checks.
//
// Written after looking at the rendered page with real NASA imagery in it, which is
// how both defects were found and neither was catchable from the markup alone:
//   at 390px the two date labels overlapped by 50px into an unreadable smear;
//   at 1440px they sat 75px below the fold on a 726px-tall pane, so a viewer saw two
//   satellite images with nothing on screen saying which date each one was.
//
// Routes are REGEXES on purpose. The leading-`**` glob form matches nothing on
// Playwright 1.49.1, which is the version this repository pins.

const { chromium } = require('playwright');
const http=require('http'), fs=require('fs'), path=require('path');
const ROOT=require('path').resolve(__dirname,'..');
const RESULTS=[];
function check(n,p,d){ RESULTS.push({n,p:!!p}); console.log((p?'PASS  ':'FAIL  ')+n+(d!==undefined?'   ['+d+']':'')); }
function serve(dir){return new Promise(r=>{const s=http.createServer((q,p)=>{
  const f=path.join(dir,q.url==='/'?'index.html':q.url.split('?')[0]);
  fs.readFile(f,(e,b)=>{ if(e){p.statusCode=404;p.end('x');return;} p.setHeader('Content-Type','text/html');p.end(b);});
}); s.listen(0,'127.0.0.1',()=>r({server:s,port:s.address().port}));});}

(async()=>{
const {server,port}=await serve(ROOT);
const browser=await chromium.launch();
// ---------- D. The pane labels, which say WHICH date you are looking at ----------
// Found by looking at the rendered page: at 390px the two labels overlapped into an
// unreadable smear, and at 1440px they sat below the fold on a 726px-tall pane, so a
// viewer saw two satellite images with nothing saying which was which.
  for (const [w,h,tag] of [[1440,1100,'1440px'],[390,844,'390px']]) {
    const ctx=await browser.newContext({viewport:{width:w,height:h}});
    const page=await ctx.newPage();
    await page.route(/gibs\.earthdata\.nasa\.gov/, r=>r.abort());
    await page.goto('http://127.0.0.1:'+port+'/explorer/index.html');
    await page.waitForTimeout(2500);
    const L=await page.locator('#stampL').boundingBox();
    const R=await page.locator('#stampR').boundingBox();
    const P=await page.locator('#pane').boundingBox();
    const overlap = L && R && (L.x + L.width > R.x) && (R.x + R.width > L.x);
    check('D1 @'+tag+' the two date labels do not overlap', L && R && !overlap,
          L&&R ? 'left ends '+Math.round(L.x+L.width)+', right starts '+Math.round(R.x) : 'missing');
    check('D2 @'+tag+' both labels sit inside the pane', L&&R&&P &&
          L.x>=P.x-1 && R.x+R.width<=P.x+P.width+1,
          L&&R&&P ? 'pane '+Math.round(P.x)+'-'+Math.round(P.x+P.width) : 'missing');
    check('D3 @'+tag+' both labels are visible without scrolling', L&&R &&
          L.y+L.height<=h && R.y+R.height<=h,
          L&&R ? 'label bottoms at '+Math.round(L.y+L.height)+' and '+Math.round(R.y+R.height)+', viewport '+h : 'missing');
    const txt=await page.locator('#stampL').innerText();
    check('D4 @'+tag+' the left label still states its date and verification state',
          /2000/.test(txt) && /(carries data|not checked|measured empty)/.test(txt),
          txt.replace(/\s+/g,' ').slice(0,60));
    await ctx.close();
  }

server.close(); await browser.close();
const f=RESULTS.filter(x=>!x.p);
console.log('\n'+RESULTS.length+' label checks, '+(RESULTS.length-f.length)+' passed, '+f.length+' failed');
process.exit(f.length?1:0);
})().catch(e=>{console.error('HARNESS ERROR',e&&e.stack||e);process.exit(2);});
