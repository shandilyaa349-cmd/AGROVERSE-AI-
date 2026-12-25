const {chromium,devices}=require('@playwright/test'),fs=require('fs'),crypto=require('crypto');
const out='../../tmp/B04/',base='http://127.0.0.1:3001',api='http://127.0.0.1:8003';
fs.mkdirSync(out,{recursive:true});
(async()=>{
const r=await fetch(api+'/api/v1/auth/register',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:crypto.randomUUID()+'@b04.example',password:'Qa!7'+crypto.randomUUID(),full_name:'Synthetic Buyer',org_name:'B04 Synthetic Buyer',org_type:'buyer',country_code:'IN'})});
if(!r.ok)throw Error('register '+r.status);
const user=await r.json();if(!user.access_token)throw Error('no session');
const browser=await chromium.launch(),rows=[];
try{
for(const [device,width,height] of [['desktop',1440,900],['mobile',375,812]]){
for(const [name,path] of Object.entries({login:'/auth/login',search:'/products?q=rice',ask:'/ask',rfq:'/rfqs'})){
const ctx=await browser.newContext({...(device==='mobile'?devices['iPhone 13']:{}),viewport:{width,height},deviceScaleFactor:1,serviceWorkers:'block',reducedMotion:'reduce'});
if(['ask','rfq'].includes(name))await ctx.addInitScript(({a,b})=>{localStorage.setItem('agroverse_access_token',a);localStorage.setItem('agroverse_refresh_token',b)},{a:user.access_token,b:user.refresh_token});
const p=await ctx.newPage(),fail=[],focus=[],file=device+'-'+name;
const safe=u=>new URL(u).origin+new URL(u).pathname;
await ctx.route('**/*',route=>[base,api].includes(new URL(route.request().url()).origin)?route.continue():route.abort('blockedbyclient'));
p.on('response',r=>{if(r.status()>=400)fail.push([r.status(),safe(r.url())])});
p.on('requestfailed',r=>fail.push([r.failure().errorText,safe(r.url())]));
await p.goto(base+path,{waitUntil:'domcontentloaded'});
await p.waitForLoadState('networkidle',{timeout:8000}).catch(()=>{});
await p.waitForTimeout(700);
const layout=await p.evaluate(()=>({heading:document.querySelector('h1')?.innerText,overflow:document.documentElement.scrollWidth-innerWidth,scrollHeight:document.documentElement.scrollHeight,wide:[...document.querySelectorAll('main *')].filter(e=>e.clientWidth>0&&e.scrollWidth-e.clientWidth>2&&getComputedStyle(e).overflowX==='visible').slice(0,12).map(e=>[e.tagName,e.className.toString().slice(0,48),e.scrollWidth-e.clientWidth])}));
await p.screenshot({path:out+file+'.png',animations:'disabled'});
await p.screenshot({path:out+file+'-full.png',fullPage:true,animations:'disabled'});
for(let i=0;i<32;i++){
await p.keyboard.press('Tab');await p.waitForTimeout(70);
focus.push(await p.evaluate(()=>{const e=document.activeElement,b=e.getBoundingClientRect(),s=getComputedStyle(e);return {tag:e.tagName,label:(e.getAttribute('aria-label')||e.placeholder||e.innerText||e.title||e.id||e.getAttribute('href')||'').trim().slice(0,55),rect:[b.x,b.y,b.width,b.height].map(Math.round),opacity:s.opacity,visible:b.width>0&&b.height>0&&b.left<innerWidth&&b.right>0&&b.top<innerHeight&&b.bottom>0&&s.visibility==='visible'&&s.opacity!=='0',focusVisible:e.matches(':focus-visible'),outline:s.outlineStyle+' '+s.outlineWidth,shadow:s.boxShadow!=='none'}}))}
const row={file,path,final:new URL(p.url()).pathname,width,height,layout,fail,focus};rows.push(row);console.log(file,row.final,layout.heading,layout.overflow,fail.length,focus.filter(x=>!x.visible).length);
fs.writeFileSync(out+'audit.json',JSON.stringify(rows,null,2));await ctx.close()
}
}
}finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1})
