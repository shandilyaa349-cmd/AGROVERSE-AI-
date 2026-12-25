const {out}=require('./b05-local.cjs');
process.chdir(out);
const fs=require('node:fs');
const api=require(process.cwd()+'/api.json'),visible=require(process.cwd()+'/visible.json'),rfq=require(process.cwd()+'/rfq.json'),burst=require(process.cwd()+'/burst.json');
const rows=[];
function stats(label,numbers){
 if(numbers.length!==20||!numbers.every(Number.isFinite))throw Error(label);
 numbers.sort((a,b)=>a-b);
 rows.push([label,numbers.length,...[.5,.9,.95,1].map(p=>numbers[Math.ceil(numbers.length*p)-1].toFixed(1))]);
}
for(const [route,times] of Object.entries(api.apiSamples))stats(route,times);
stats('Message acceptance',api.jobs.map(x=>x.submitted));
stats('API first document citation',api.jobs.map(x=>x.evidence));
stats('Desktop visible evidence',visible.samples.map(x=>x.visible));
for(const [key,run] of [['Paced',rfq],['Burst',burst]]){
 if(!run.finished||Object.keys(run.pages).length!==2)throw Error('unfinished');
 for(const [device,samples] of Object.entries(run.pages))stats(key+' '+device,samples.map(x=>x.load));
}
const table=[['Metric','Samples','p50 ms','p90 ms','p95 ms','Max ms'],...rows];
fs.writeFileSync('results.csv',table.map(r=>r.join(',')).join('\n')+'\n');
const lines=['# B05 verification', '', 'Isolated PostgreSQL and local worker polling every two seconds. Synthetic buyer on a simulated trial for ASK, with no payment provider. Frontend 3001 with Playwright routing the local API to 8004. No network or CPU throttling. Headless Chromium '+visible.browser+' on '+api.host.join(' / ')+' GiB. Fresh browser contexts. Desktop 1440 × 900, mobile emulation 375 × 812, DPR 1. One warm-up excluded per series. Nearest rank uses sorted observation ceil(p × n), indexed from 1.', '', ...table.map((r,i)=>(i===1?'|---|---:|---:|---:|---:|---:|\n':'')+'| '+r.join(' | ')+' |'), '',
'API timings cover request through JSON parsing. First API evidence starts at message submission and ends at the first job poll containing the attachment ID in document citations, waiting 150 ms between polls. Visible evidence uses a separate desktop run, from Enter to the synthetic 100 tonnes excerpt in the assistant answer naming b05-rice.txt. The browser checks viewport bounds and hit testing after two animation frames. Scroll assistance occurred in '+visible.samples.filter(s=>s.scrolled).length+' samples. This is a browser visibility measurement, not a hardware display timestamp. Do not subtract the independent series to estimate rendering cost.',
'','RFQ measures navigation start to loadEventEnd. Paced runs wait 4 seconds between contexts. Burst runs start each device group after a 61-second idle period with no added delay between navigations. Background requests monitored through a 250 ms grace period after the heading was visible. Neither test guarantees unlimited throughput.',
'',...Object.entries({api,visible,rfq,burst}).map(([name,data])=>name+' recorded errors: '+data.errors.length+'  ')];
fs.writeFileSync('report.md',lines.join('\n')+'\n');console.log(rows);
