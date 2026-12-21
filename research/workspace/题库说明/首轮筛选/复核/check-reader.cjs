const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');
const html=fs.readFileSync('../首轮筛选逐题检索.html','utf8');
const refs={};
const document={getElementById(key){return refs[key]??={value:'',textContent:'',innerHTML:''}},querySelectorAll(){return []}};
document.getElementById('inventory').textContent=html.split('application/octet-stream">')[1].split('</script>')[0];
const source=html.split('<script>')[1].split('</script>')[0];
const ctx=vm.createContext({document,console,Blob,atob,DecompressionStream,Response,clearTimeout,setTimeout});
const run=js=>vm.runInContext(js,ctx);
(async()=>{
 await run(source);
 assert.equal(run('ready'),true);
 const checks=[
 ["scope=0",143752],["scope=1",19564],["scope=2",13230],["scope=3",771],["scope=4",124188],
 ["scope=0;el('source').value='OQ'",0],["el('source').value='SB'",81],["el('flag').value='hist'",30],
 ["el('flag').value='';el('source').value='';el('queue').value='10'",1],
 ["el('queue').value='';el('query').value='SS:55224'",1],["el('query').value='';el('topic').value='SEC-02'",1],
 ["el('topic').value='';el('flag').value='near'",1081],["el('flag').value='same'",2675],["el('flag').value='limit'",7824],
 ["el('flag').value='pending'",314],["el('flag').value='sketch'",118009],
 ["el('flag').value='';el('area').value='自然科学'",332],["el('area').value='';el('kind').value='任务'",17880]
 ];
 for(const [s,n] of checks){run(s+';filter()');assert.equal(run('result.length'),n,s)}
 assert.equal(run("new Set(data.map(r=>r[0])).size"),143752);
 assert.equal(run("data.every(r=>r[6]&&r[7]&&r[8]&&r[15]&&r[16]&&shared[r[12]][2]&&meta.topics[r[1]])"),true);
 assert.equal(run("el('reset').onclick();page=Math.ceil(result.length/size)-1;render();el('list').innerHTML.split('<summary>').length-1"),2);
 assert.equal(run("esc('<img>')"),'&lt;img&gt;');
 assert.equal(run("safeLink('javascript:void(0)','x')"),'');
 console.log('Reader data, last page, '+checks.length+' filters, links and escaping PASS');
})().catch(e=>{console.error(e);process.exit(1)})
