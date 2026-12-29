const { chromium } = require('playwright');
const http=require('http'), fs=require('fs'), path=require('path');
const { png } = require('./mkpng.cjs');
const ROOT=require('path').resolve(__dirname,'..');
const LIVE = process.env.LIVE !== '0';
const R=[];
function check(n,p,d){ R.push({n,p:!!p}); console.log((p?'PASS  ':'FAIL  ')+n+(d!==undefined?'   ['+d+']':'')); }
const BIG=png(100000,[40,90,130]), SMALL=png(400,[0,0,0]), AT=png(2048,[9,9,9]), OVER=png(2049,[9,9,9]);
function serve(dir){return new Promise(r=>{const s=http.createServer((q,p)=>{
  const f=path.join(dir,q.url==='/'?'index.html':q.url.split('?')[0]);
  fs.readFile(f,(e,b)=>{ if(e){p.statusCode=404;p.end('x');return;} p.setHeader('Content-Type','text/html');p.end(b);});
}); s.listen(0,'127.0.0.1',()=>r({server:s,port:s.address().port}));});}

(async()=>{
const {server,port}=await serve(ROOT);
const browser=await chromium.launch();

// ---------- A. Against the LIVE GIBS service ----------
if (LIVE) {
  const ctx=await browser.newContext(); const page=await ctx.newPage();
  const errs=[]; page.on('pageerror',e=>errs.push(String(e)));
  await page.goto('http://127.0.0.1:'+port+'/explorer/index.html');
  await page.waitForFunction(()=>{
    const t=document.getElementById('readout').innerText;
    return /left/.test(t)&&/right/.test(t)&&!/reading/.test(t)&&/tiles carry data|not measured/.test(t);
  },null,{timeout:120000});
  await page.waitForTimeout(1000);
  const ro=await page.locator('#readout').innerText();
  check('A1 live: both panes measured, not fallback', !/not measured/.test(ro), ro.replace(/\s+/g,' ').slice(0,200));
  const m=ro.match(/(\d+) of 12 tiles carry data/g)||[];
  check('A2 live: WELD 2000 and S30 2024-02-10 both return real tiles',
        m.length===2 && m.every(s=>Number(s.match(/\d+/)[0])>0), m.join(' / '));
  const imgs=await page.$$eval('#gridA img',e=>e.filter(i=>i.naturalWidth>0).length);
  const imgsB=await page.$$eval('#gridB img',e=>e.filter(i=>i.naturalWidth>0).length);
  check('A3 live: real NASA imagery decodes in both panes', imgs>0&&imgsB>0, imgs+' left, '+imgsB+' right');
  check('A4 live: no uncaught errors against the real service', errs.length===0, errs.join('|').slice(0,200));

  // A real one-month scan against NASA, for a month we already measured independently.
  await page.selectOption('#scanYear','2024'); await page.selectOption('#scanMonth','2');
  await page.selectOption('#scanLayer','s30');
  await page.locator('#scanGo').click();
  await page.waitForFunction(()=>/^Done\./.test(document.getElementById('scanlog').textContent),null,{timeout:180000});
  const log=await page.locator('#scanlog').innerText();
  check('A5 live: in-page scan of Feb 2024 reproduces the sandbox scan exactly (4 of 29)',
        /4 of 29 days carry data/.test(log), log);
  const res=await page.locator('#result').inputValue();
  // Parse only the "carries data" block, which ends at the blank line before "empty".
  const block=(res.split(/\ncarries data[^\n]*\n/)[1]||'').split('\n\n')[0];
  const dates=(block.match(/2024-02-\d\d/g)||[]).join(',');
  check('A6 live: it finds the same four dates the sandbox found',
        dates==='2024-02-05,2024-02-10,2024-02-15,2024-02-25', dates);
  await ctx.close();
}

// ---------- B. The instrument, with fixtures of known size ----------
{
  const ctx=await browser.newContext(); const page=await ctx.newPage();
  await page.route(/size-probe\/at$/,   r=>r.fulfill({status:200,contentType:'image/png',headers:{'Access-Control-Allow-Origin':'*'},body:AT}));
  await page.route(/size-probe\/over$/, r=>r.fulfill({status:200,contentType:'image/png',headers:{'Access-Control-Allow-Origin':'*'},body:OVER}));
  await page.route(/size-probe\/gone$/, r=>r.fulfill({status:404,contentType:'text/plain',headers:{'Access-Control-Allow-Origin':'*'},body:'no'}));
  await page.route(/gibs\.earthdata\.nasa\.gov/, r=>{
    const col=Number(r.request().url().match(/\/(\d+)\.(?:png|jpg)$/)[1]);
    r.fulfill({status:200,contentType:'image/png',headers:{'Access-Control-Allow-Origin':'*'},body: col%2===0?BIG:SMALL});
  });
  await page.goto('http://127.0.0.1:'+port+'/explorer/index.html');
  await page.waitForFunction(()=>/6 of 12 tiles carry data/.test(document.getElementById('readout').innerText),null,{timeout:30000});
  check('B1 pane reports 6 of 12 and the right median', /median 97\.7 kB/.test(await page.locator('#readout').innerText()));
  check('B2 six displayed, six void',
        await page.locator('#gridA img').count()===6 && await page.locator('#gridA .cell.void').count()===6);
  const b=await page.evaluate(async()=>{const f=window.__timeteller_measureTile;return{
    t:window.__timeteller_EMPTY_BYTES,
    at:await f('https://x.test/size-probe/at'), over:await f('https://x.test/size-probe/over'),
    gone:await f('https://x.test/size-probe/gone'), dead:await f('https://nothing.invalid.test/size-probe/d')};});
  check('B3 threshold is 2048', b.t===2048, b.t);
  check('B4 exactly 2048 bytes is empty', b.at.state==='empty'&&b.at.bytes===2048, JSON.stringify(b.at));
  check('B5 2049 bytes carries data', b.over.state==='data'&&b.over.bytes===2049, JSON.stringify(b.over));
  check('B6 HTTP error is a failure, not an empty', b.gone.state==='fail', JSON.stringify(b.gone));
  check('B7 unreachable host is a failure, not an empty', b.dead.state==='fail', JSON.stringify(b.dead));
  await ctx.close();
}

// ---------- C. Catalogue honesty, offline ----------
{
  const ctx=await browser.newContext(); const page=await ctx.newPage();
  await page.route(/gibs\.earthdata\.nasa\.gov/, r=>r.abort());
  await page.goto('http://127.0.0.1:'+port+'/explorer/index.html');
  await page.waitForTimeout(2500);
  const ticks=await page.locator('.tick').count();
  check('C1 all 70 verified catalogue entries render', ticks===70, ticks+' ticks');
  const data=await page.locator('.tick[data-state="data"]').count();
  const empty=await page.locator('.tick[data-state="empty"]').count();
  check('C2 42 carry data, 28 measured empty, for Dhaka', data===42&&empty===28, data+' data, '+empty+' empty');
  check('C3 nothing is left unverified at Dhaka', await page.locator('.tick[data-state="unverified"]').count()===0);
  check('C4 WELD 1983-85 shown as measured empty',
        await page.locator('.tick[data-state="empty"]', {hasText:'1983'}).count()===1);
  check('C5 WELD 1988 shown as carrying data',
        await page.locator('.tick[data-state="data"]', {hasText:'1988'}).count()===1);
  // The crucial honesty property: Dhaka's evidence must not transfer to another subject.
  await page.locator('#subjects button',{hasText:'Sylhet haors'}).click();
  await page.waitForTimeout(1500);
  check('C6 switching subject forgets every Dhaka measurement',
        await page.locator('.tick[data-state="data"]').count()===0 &&
        await page.locator('.tick[data-state="unverified"]').count()===70,
        await page.locator('.tick[data-state="unverified"]').count()+' unverified at Sylhet');
  const ro=await page.locator('#readout').innerText();
  check('C7 Sylhet uses its own computed tile block', /x3091-3094/.test(ro)&&/y1754-1756/.test(ro));
  check('C8 unreachable tiles are never reported as empty', !/0 of 12 tiles carry data/.test(ro));
  check('C9 and are reported as displayed-but-not-measured', /displayed, not measured/.test(ro));
  await ctx.close();
}
server.close(); await browser.close();
const f=R.filter(r=>!r.p);
console.log('\n'+R.length+' checks, '+(R.length-f.length)+' passed, '+f.length+' failed');
process.exit(f.length?1:0);
})().catch(e=>{console.error('HARNESS ERROR',e);process.exit(2);});
