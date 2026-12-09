const { chromium } = require('playwright');
const { AUDIT } = require('./contrast-lib.cjs');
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
  await pg.route(/gibs\.earthdata\.nasa\.gov/, r=>r.abort());
  await pg.goto('http://127.0.0.1:'+port+'/index.html');
  await pg.waitForTimeout(2500);
  const a=await pg.evaluate(AUDIT, { skipSelectors: ['.grid','textarea','.divider'] });
  console.log(`${tag}: measured ${a.measured} text nodes, ${a.fails.length} below AA, ${a.skipped.length} excluded (${a.skipped.join('; ')})`);
  a.fails.forEach(f=>console.log('   '+JSON.stringify(f)));
  if(a.measured<60){console.log('   MEASURED TOO LITTLE — treat as BROKEN');bad++;}
  bad+=a.fails.length;
  await ctx.close();
}
server.close();await br.close();
process.exit(bad?1:0);
})().catch(e=>{console.error('ERR',e);process.exit(2);});
