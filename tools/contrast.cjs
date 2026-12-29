const { chromium } = require('playwright');
const { AUDIT } = require('./contrast-lib.cjs');
const http=require('http'), fs=require('fs'), path=require('path');
const ROOT=process.env.ROOT||require('path').resolve(__dirname,'..');
// Overridable so a negative control can force the wait to time out and check
// that a timed-out wait is reported rather than swallowed.
const WAIT_TIMEOUT_MS=Number(process.env.WAIT_TIMEOUT_MS||60000);
const WAIT_STABLE_TICKS=Number(process.env.WAIT_STABLE_TICKS||3);
// Both pages this repository serves at its root are audited here. `/index.html`
// is the chapter index, `/explorer/index.html` is the product page the
// behaviour and label suites drive. The explorer used to sit at the root; it
// moved when the index was added, and this list is the one place that has to
// know. Overridable so a control can audit a single page.
const PAGES=(process.env.PAGES||'/index.html,/explorer/index.html').split(',').filter(Boolean);
function serve(d){return new Promise(r=>{const s=http.createServer((q,p)=>{
 const f=path.join(d,q.url==='/'?'index.html':q.url.split('?')[0]);
 fs.readFile(f,(e,b)=>{if(e){p.statusCode=404;p.end('x');return;}p.setHeader('Content-Type','text/html');p.end(b);});});
 s.listen(0,'127.0.0.1',()=>r({server:s,port:s.address().port}));});}
(async()=>{
const {server,port}=await serve(ROOT);
const br=await chromium.launch();
let bad=0;
for(const [pagePath,w,h,tag] of PAGES.flatMap((p)=>[[p,1440,1000,'1440px'],[p,390,844,'390px']])){
  const ctx=await br.newContext({viewport:{width:w,height:h},deviceScaleFactor:2});
  const pg=await ctx.newPage();
  await pg.route(/gibs\.earthdata\.nasa\.gov/, r=>r.abort());
  await pg.goto('http://127.0.0.1:'+port+pagePath,{waitUntil:'domcontentloaded'});
  // Wait for the condition, not the clock: text nodes stop appearing. A fixed
  // 2,500 ms was both too long on a fast machine and, under a software
  // rasteriser where requestAnimationFrame stalls for seconds, capable of
  // auditing a page that had not finished building itself -- which would be
  // read as a page with little text rather than as a measurement taken too
  // early. `tools/contrast-chapters.cjs` has used this wait since it was
  // written; this is the same one. The `measured < 60` guard below is what
  // turns a too-early audit into a failure rather than a clean bill of health.
  let settled=true;
  try{
    // `ticks` is passed as an ARGUMENT, not closed over. The predicate runs
    // inside the page, where a Node-side constant does not exist: referencing
    // one throws on every poll, the wait can never be satisfied, and it fails
    // only as a timeout -- which is precisely what the `settled` report below
    // was added to make visible. It caught this on its first run.
    await pg.waitForFunction((ticks)=>{
      const n=document.querySelectorAll('body *').length;
      if(window.__last===n){window.__stable=(window.__stable||0)+1;}else{window.__stable=0;}
      window.__last=n;return window.__stable>=ticks;
    },WAIT_STABLE_TICKS,{timeout:WAIT_TIMEOUT_MS,polling:300});
  }catch{settled=false;}
  const a=await pg.evaluate(AUDIT, { skipSelectors: ['.grid','textarea','.divider'] });
  console.log(`${pagePath} @ ${tag}: measured ${a.measured} text nodes, ${a.fails.length} below AA, ${a.skipped.length} excluded (${a.skipped.join('; ')})`);
  a.fails.forEach(f=>console.log('   '+JSON.stringify(f)));
  // A wait that TIMED OUT must not look like a wait that succeeded. The
  // `catch` used to swallow it and audit whatever was on screen, and the
  // `measured < 60` guard cannot tell the difference: a negative control that
  // audited this page immediately after domcontentloaded still measured 220 of
  // 222 text nodes, far above the floor. So on this page the floor cannot
  // detect a too-early audit, and the only honest signal is whether the page
  // actually settled.
  if(!settled){console.log('   WAIT DID NOT SETTLE in '+WAIT_TIMEOUT_MS+' ms — the audit below was taken on an unfinished page, treat as BROKEN');bad++;}
  if(a.measured<60){console.log('   MEASURED TOO LITTLE — treat as BROKEN');bad++;}
  bad+=a.fails.length;
  await ctx.close();
}
server.close();await br.close();
process.exit(bad?1:0);
})().catch(e=>{console.error('ERR',e);process.exit(2);});
