import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {existsSync} from 'node:fs';
import {createServer} from 'node:http';
import {mkdtemp, mkdir, writeFile, readFile, rm, symlink, cp, chmod} from 'node:fs/promises';
import http from 'node:http';
import {chromium} from 'playwright-core';
import {PNG} from 'pngjs';
import {DEFAULTS, comparePNG, validateReview, validateApp, validateReport, validateSources, validateAmendment, readSources} from './story-images.mjs';
import {startPreview} from './story-preview.mjs';
import {launchBrowser} from './storybook.mjs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';

const here = path.dirname(fileURLToPath(import.meta.url));
// Keep a single installed browser across separate command processes. Never download one.
if(!process.env.CHROME_PATH&&existsSync(chromium.executablePath())) process.env.CHROME_PATH=chromium.executablePath();
const sha = b => createHash('sha256').update(b).digest('hex');
async function cli(...args) {
  const child = spawn(process.execPath, [path.join(here,'storybook.mjs'), ...args], {cwd:here});
  let stdout='', stderr='';
  child.stdout.on('data', b=>stdout+=b); child.stderr.on('data',b=>stderr+=b);
  const code = await new Promise((resolve,reject)=>{child.on('error',reject); child.on('close',resolve);});
  return {code, stdout, stderr, json:JSON.parse(stdout)};
}
async function fixture(t) {
  const dir = await mkdtemp(path.join(here,'node_modules/story-test-'));
  t.after(()=>rm(dir,{recursive:true,force:true}));
  await writeFile(path.join(dir,'view.js'),'export const view = "real project";\n');
  const server = createServer((req,res)=>{
    if (server.extra?.(req,res)) return;
    if (req.url==='/index.json') {res.setHeader('Content-Type','application/json');res.end(JSON.stringify({v:5,entries:{'checkout-ready':{id:'checkout-ready',type:'story'}}}));return;}
    if (req.url.startsWith('/iframe.html') || req.url.startsWith('/app')) {
      res.setHeader('Content-Type','text/html');
      res.end('<!doctype html><style>html,body{margin:0;background:white}#pixel{position:absolute;left:10px;top:10px;width:1px;height:1px;background:'+ (req.url.includes('changed')?'red':'black')+'}</style><div id="ready">Checkout</div><div id="pixel"></div>');return;
    }
    res.writeHead(404);res.end();
  });
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  t.after(()=>new Promise(r=>server.close(r)));
  const origin=`http://127.0.0.1:${server.address().port}`;
  const input={revision:'review-1',origin,sourceRoot:dir,sources:['view.js'],cases:[{id:'checkout',screen:'Checkout',state:'Ready',storyId:'checkout-ready',ready:'#ready',proposed:[]}]};
  const inputFile=path.join(dir,'input.json');await writeFile(inputFile,JSON.stringify(input));
  return {dir,input,inputFile,origin,server};
}
async function approve(dir) {
  const report=await readFile(path.join(dir,'report.json')), sources=await readFile(path.join(dir,'sources.json'));
  await writeFile(path.join(dir,'approval.json'),JSON.stringify({v:1,revision:JSON.parse(report).revision,reportSha256:sha(report),sourcesSha256:sha(sources),threads:[]}));
}

test('real-browser commands capture default coverage, compare the app, and detect one changed pixel', {timeout:120000}, async t=>{
  const {dir,inputFile,origin,server}=await fixture(t);
  const out=path.join(dir,'review');
  const capture=await cli('capture',inputFile,out);
  assert.equal(capture.code,0,capture.stdout+'\n'+capture.stderr);
  assert.match(capture.stderr,/checkout.*desktop/);
  const report=JSON.parse(await readFile(path.join(out,'report.json')));
  assert.equal(report.views.length,2);
  assert.deepEqual(report.views.map(v=>v.status),['ready','ready']);
  assert.deepEqual(report.views.map(v=>v.variant.width),[1440,390]);
  assert.match(report.environment,/locale=en-US.*timezone=UTC/);
  assert.equal((await cli('capture',inputFile,out)).code,2,'immutable destination');
  await approve(out);
  const app=path.join(dir,'app.json');
  const routes=['desktop','mobile'].map(variant=>({id:'checkout',variant,path:'/app',ready:'#ready'}));
  await writeFile(app,JSON.stringify({revision:'compare-1',origin,routes}));
  // Comparison must not need a running Storybook index.
  server.extra=(req,res)=>{if(req.url==='/index.json'){res.writeHead(503);res.end();return true;}return false;};
  const prior=path.join(dir,'prior');await cp(out,prior,{recursive:true});
  const priorReport=JSON.parse(await readFile(path.join(prior,'report.json')));priorReport.revision='review-prior';
  await chmod(path.join(prior,'report.json'),0o644);await writeFile(path.join(prior,'report.json'),JSON.stringify(priorReport));await approve(prior);
  const updated=path.join(dir,'updated.json');await writeFile(updated,JSON.stringify([{id:'checkout',variant:'mobile'}]));
  const match=await cli('compare',out,app,path.join(dir,'match'),'--previous',prior,'--updated',updated);
  assert.equal(match.code,0,match.stdout+'\n'+match.stderr);
  assert.equal(match.json.previousRevision,'review-prior');
  assert.deepEqual(match.json.updated,[{id:'checkout',variant:'mobile'}]);
  const matched=JSON.parse(await readFile(path.join(dir,'match/report.json')));
  assert.ok(matched.views.every(v=>v.status==='match'&&v.changedPixels===0));
  routes[1].path='/app?changed=1';
  await writeFile(app,JSON.stringify({revision:'compare-2',origin,routes}));
  const changed=await cli('compare',out,app,path.join(dir,'changed'));
  assert.equal(changed.code,1,changed.stdout+'\n'+changed.stderr);
  const compared=JSON.parse(await readFile(path.join(dir,'changed/report.json')));
  assert.equal(compared.views[1].changedPixels,1,JSON.stringify(compared.views[1]));
  assert.equal(compared.views[1].status,'changed');
  assert.ok(compared.views[1].diff);
  assert.equal(compared.origin,origin);
  await assert.rejects(readFile(path.join(dir,'changed/sources.json')));
  for(const damage of ['receipt','source','image','symlink','environment','missing-route']) {
    const copy=path.join(dir,damage);await cp(out,copy,{recursive:true});
    const reportFile=path.join(copy,'report.json'),sourceFile=path.join(copy,'sources.json');
    if(damage==='receipt') await writeFile(path.join(copy,'approval.json'),'{}');
    if(damage==='source') {await chmod(sourceFile,0o644);await writeFile(sourceFile,'[]');}
    if(damage==='image') {const file=path.join(copy,'images',report.views[0].expected+'.png');await chmod(file,0o644);await writeFile(file,'bad png');}
    if(damage==='symlink') {const file=path.join(copy,'images',report.views[0].expected+'.png');await rm(file);await symlink(path.join(out,'images',report.views[0].expected+'.png'),file);}
    if(damage==='environment') {const data=JSON.parse(await readFile(reportFile));data.environment+=' changed';await chmod(reportFile,0o644);await writeFile(reportFile,JSON.stringify(data));await approve(copy);}
    const input={revision:'check-'+damage,origin,routes:damage==='missing-route'?routes.slice(1):routes};
    await writeFile(app,JSON.stringify(input));
    const result=await cli('compare',copy,app,path.join(dir,'result-'+damage));
    assert.equal(result.code,damage==='environment'?1:2,damage+result.stdout);
    if(damage==='environment') {
      const blocked=JSON.parse(await readFile(path.join(dir,'result-'+damage,'report.json')));
      assert.ok(blocked.views.every(v=>v.status==='unverified'&&/environment/.test(v.error)));
    }
  }
});


function rawRequest(port, target, host=`127.0.0.1:${port}`) {
  return new Promise((resolve,reject)=>{
    const req=http.get({host:'127.0.0.1',port,path:target,headers:{Host:host}},res=>{
      const chunks=[];res.on('data',b=>chunks.push(b));res.on('end',()=>resolve({status:res.statusCode,headers:res.headers,body:Buffer.concat(chunks).toString()}));
    });req.on('error',reject);
  });
}
test('static preview requires both Storybook entry points before listening', async t=>{
  const {dir,origin}=await fixture(t);
  const root=path.join(dir,'static');await mkdir(root);
  for(const [present,missing] of [['iframe.html','index.html'],['index.html','iframe.html']]) {
    await writeFile(path.join(root,present),'<!doctype html>');
    await assert.rejects(async()=>{
      const preview=await startPreview(root,{port:0,companion:origin});
      await new Promise(r=>preview.close(r));
    },new RegExp(`missing.*${missing.replace('.','\\.')}`,'i'));
    await rm(path.join(root,present));
  }
});

test('local Storybook manager opens an interactive canvas under the preview CSP', {timeout:40000}, async t=>{
  const {dir,origin}=await fixture(t);
  const root=path.join(dir,'static');await mkdir(root);
  await writeFile(path.join(root,'index.html'),`<!doctype html>
    <h1>Storybook</h1><iframe title="Canvas"></iframe><script>
    const story = new URLSearchParams(location.search).get('path').split('/').pop();
    document.querySelector('iframe').src = '/iframe.html?id=' + encodeURIComponent(story) + '&viewMode=story';
    </script>`);
  await writeFile(path.join(root,'iframe.html'),`<!doctype html>
    <button hidden>Ready</button><script>
    const button = document.querySelector('button');
    button.hidden = new URLSearchParams(location.search).get('id') !== 'checkout-ready';
    button.addEventListener('click', () => button.textContent = 'Confirmed');
    </script>`);
  const preview=await startPreview(root,{port:0,companion:origin});
  t.after(()=>new Promise(r=>preview.close(r)));
  const browser=await launchBrowser();t.after(()=>browser.close());
  const page=await browser.newPage();
  await page.goto(`http://127.0.0.1:${preview.address().port}/?path=/story/checkout-ready`);
  const button=page.frameLocator('iframe[title="Canvas"]').getByRole('button',{name:'Ready'});
  await button.click({timeout:3000});
  await page.frameLocator('iframe[title="Canvas"]').getByRole('button',{name:'Confirmed'}).waitFor({timeout:3000});
});

test('static preview rejects protected paths and foreign hosts; bridge stays live after marker removal', {timeout:40000}, async t=>{
  const {dir,origin}=await fixture(t);
  const root=path.join(dir,'static');await mkdir(root);
  await writeFile(path.join(root,'iframe.html'),'<!doctype html><div hidden><img loading="lazy" src="/manager-splash.png"></div><div id="ready">Real screen</div>');
  await writeFile(path.join(root,'index.html'),'hello');
  await writeFile(path.join(root,'.env'),'SECRET=not-public');
  await writeFile(path.join(root,'leak.map'),'not-public');
  await symlink(path.join(dir,'view.js'),path.join(root,'escape.js'));
  const preview=await startPreview(root,{port:0,companion:origin});
  t.after(()=>new Promise(r=>preview.close(r)));
  const port=preview.address().port, storyOrigin=`http://127.0.0.1:${port}`;
  const served=await rawRequest(port,'/iframe.html');
  assert.equal(served.status,200);
  assert.equal(served.headers['referrer-policy'],'no-referrer');
  assert.equal(served.headers['content-security-policy'].split('; ').find(d=>d.startsWith('frame-ancestors ')),`frame-ancestors 'self' ${origin}`);
  for(const target of ['/../view.js','/%2e%2e/view.js','/escape.js','/.env','/%2eenv','/leak.map','/missing/','/%00','/a%5c..%5cview.js']) {
    assert.ok((await rawRequest(port,target)).status>=400,target);
  }
  assert.equal((await rawRequest(port,'/iframe.html','evil.example')).status,403);
  const browser=await launchBrowser();t.after(()=>browser.close());
  const page=await browser.newPage();
  // The companion and product are genuinely distinct origins; no token in the product URL.
  await page.goto(origin+'/app');
  await page.evaluate(url=>{
    window.messages=[];window.addEventListener('message',e=>window.messages.push({data:e.data,origin:e.origin}));
    const frame=document.createElement('iframe');frame.src=url;frame.sandbox='allow-scripts allow-same-origin';document.body.append(frame);
  },storyOrigin+'/iframe.html#quirk='+encodeURIComponent('#ready'));
  await page.waitForFunction(()=>window.messages.length>=1);
  const frame=page.frames().find(f=>f.url().startsWith(storyOrigin));
  await frame.locator('#ready').evaluate(el=>el.remove());
  await page.waitForFunction(()=>window.messages.length>=2);
  const messages=await page.evaluate(()=>window.messages);
  assert.deepEqual(messages[0],{data:{type:'quirk-story-ready',path:'/iframe.html'},origin:storyOrigin});
  assert.equal(messages[1].data.type,'quirk-story-ready');
  // Without the opt-in fragment the injected bridge is inert.
  const selectFrame=async url=>page.evaluate(src=>{
    document.querySelector('iframe').remove();
    window.messages=[];
    const frame=document.createElement('iframe');frame.src=src;frame.sandbox='allow-scripts allow-same-origin';document.body.append(frame);
  },url);
  await selectFrame(storyOrigin+'/iframe.html');
  await page.waitForTimeout(1400);assert.deepEqual(await page.evaluate(()=>window.messages),[],'removed frame cannot keep its heartbeat alive');
  await selectFrame(storyOrigin+'/iframe.html#quirk='+encodeURIComponent('#ready'));
  await page.waitForFunction(()=>window.messages.length>=1);
  preview.closeAllConnections();await new Promise(r=>preview.close(r));
  await page.waitForTimeout(1000);
  const lastCount=await page.evaluate(()=>window.messages.length);
  await page.waitForTimeout(2200);
  assert.equal(await page.evaluate(()=>window.messages.length),lastCount,'disconnected server cannot renew readiness');
});

test('input and evidence boundaries reject unsafe, incomplete and inconsistent data', async t=>{
  const {input}=await fixture(t);
  for(const mutate of [
    x=>x.origin='http://localhost:6006',x=>x.origin='http://127.0.0.1:0',
    x=>x.sources=['../secret'],x=>x.sources=['.env'],x=>x.sources=['keys/private-key.pem'],
    x=>x.cases.push({...x.cases[0],id:'duplicate'}),x=>x.cases[0].storyId='bad/path',
    x=>x.cases[0].variants=[{id:'mobile',width:390,height:844,theme:'default'}],
    x=>x.cases[0].variants=[{id:'dark',width:390,height:844,theme:'dark'}],
    x=>x.cases[0].variants=[{id:'huge',width:1.5,height:844,theme:'default'}],
  ]) {const copy=structuredClone(input);mutate(copy);assert.throws(()=>validateReview(copy));}
  const rows=validateReview(input);
  const good={v:1,revision:input.revision,mode:'review',origin:input.origin,environment:'test',inventory:input.cases,views:rows.map(v=>({...v,status:'ready',expected:'a'.repeat(64)}))};
  validateReport(good);
  for(const mutate of [x=>x.views.pop(),x=>x.views[0].variant.width=20,x=>x.views[0].storyPath='/app',x=>x.views[0].actual='b'.repeat(64),x=>{x.views[0].status='unverified';}]) {
    const copy=structuredClone(good);mutate(copy);assert.throws(()=>validateReport(copy));
  }
  const routes=rows.map(v=>({id:v.id,variant:v.variant.id,path:'/app',ready:v.ready}));
  for(const value of ['//evil.test/app','/app?token=private','/../app','/app#fragment','/iframe.html?id=checkout-ready']) {
    const copy=structuredClone(routes);copy[0].path=value;
    assert.throws(()=>validateApp({revision:'next',origin:input.origin,routes:copy},rows,input.revision));
  }
  assert.throws(()=>validateSources([{path:'view.js',text:'const API_KEY = "secretvalue123456";'}]),'signed sources must not become a credential bypass');
  const prior=structuredClone(good), next=structuredClone(good);next.revision='review-2';
  next.views[1].expected='b'.repeat(64);
  validateAmendment(next,prior,[{id:'checkout',variant:'mobile'}]);
  next.views[0].ready='#other';
  assert.throws(()=>validateAmendment(next,prior,[{id:'checkout',variant:'mobile'}]));
});

test('variant expansion accepts implicit or explicit default pairs without duplicate views', async t=>{
  const {input}=await fixture(t);
  const extra={id:'wide',width:1920,height:1080,theme:'default'};
  for(const variants of [undefined,[],[extra],[...DEFAULTS],[...DEFAULTS,extra]]) {
    const copy=structuredClone(input);
    if(variants!==undefined) copy.cases[0].variants=structuredClone(variants);
    const rows=validateReview(copy),ids=rows.map(v=>v.variant.id);
    assert.deepEqual(ids,variants?.some(v=>v.id==='wide')?['desktop','mobile','wide']:['desktop','mobile']);
    assert.equal(new Set(ids).size,rows.length);
    validateReport({v:1,revision:copy.revision,mode:'review',origin:copy.origin,environment:'test',inventory:copy.cases,views:rows.map(v=>({...v,status:'ready',expected:'a'.repeat(64)}))});
  }
  for(const variants of [[DEFAULTS[0]],[...DEFAULTS,DEFAULTS[0]],[{...DEFAULTS[0],width:1000},DEFAULTS[1]],[...DEFAULTS,extra,extra]]) {
    const copy=structuredClone(input);copy.cases[0].variants=structuredClone(variants);
    assert.throws(()=>validateReview(copy));
  }
});

test('lossless comparison includes alpha and incompatible dimensions',()=>{
  const one=new PNG({width:1,height:1});one.data.set([255,1,2,255]);
  const two=new PNG({width:1,height:1});two.data.set([255,1,2,254]);
  assert.equal(comparePNG(PNG.sync.write(one),PNG.sync.write(two)).changedPixels,1);
  const wider=new PNG({width:2,height:1});wider.data.set(one.data);wider.data.set(one.data,4);
  assert.equal(comparePNG(PNG.sync.write(one),PNG.sync.write(wider)).changedPixels,1);
});


test('real browser records unstable, missing assets and blocked networks without partial success', {timeout:120000}, async t=>{
  const {dir,input,origin,server}=await fixture(t);
  let externalRequests=0, backendRequests=0;
  const external=createServer((_req,res)=>{externalRequests++;res.end('must not be reached');});
  await new Promise(r=>external.listen(0,'127.0.0.1',r));
  t.after(()=>new Promise(r=>external.close(r)));
  const remote=`http://127.0.0.1:${external.address().port}`;
  const cases=['stable','unstable','external','hidden-external','redirect','socket','popup','asset','backend','eventsource'];
  server.extra=(req,res)=>{
    if(req.url==='/index.json') {res.setHeader('Content-Type','application/json');res.end(JSON.stringify({entries:Object.fromEntries(cases.map(id=>[id,{id,type:'story'}]))}));return true;}
    if(req.url==='/api') {backendRequests++;res.end('{}');return true;}
    if(!req.url.startsWith('/iframe.html')) return false;
    const key=new URL(req.url,origin).searchParams.get('id');
    if(key==='redirect') {res.writeHead(302,{Location:remote+'/private'});res.end();return true;}
    const script={
      unstable:`const c=document.createElement('canvas');c.width=8;c.height=8;document.body.append(c);const ctx=c.getContext('2d');function draw(){const data=ctx.createImageData(8,8);crypto.getRandomValues(data.data);ctx.putImageData(data,0,0);requestAnimationFrame(draw)}draw();`,
      external:`fetch('${remote}/private').catch(()=>{})`,
      socket:`new WebSocket('${remote.replace('http:','ws:')}/private')`,
      popup:`window.open('${remote}/private')`,
      backend:`fetch('/api',{method:'POST',body:'sample'}).catch(()=>{})`,
      eventsource:`new EventSource('/api')`,
    }[key]||'';
    res.setHeader('Content-Type','text/html');
    res.end('<!doctype html>'+(new URL(req.url,origin).searchParams.get('globals')==='theme:dark'?'<div id="theme-dark">Dark</div>':'')+'<div id="ready">'+key+'</div>'+(key==='asset'?'<img src="/missing.png">':'')+(key==='stable'?'<div hidden><img loading="lazy" src="/manager-splash.png"></div>':'')+(key==='hidden-external'?'<div hidden><img src="'+remote+'/hidden.png"></div>':'')+'<script>'+script+'</script>');return true;
  };
  input.revision='network-review';input.cases=cases.map(id=>({id,screen:'Checkout',state:id,storyId:id,ready:'#ready',proposed:[]}));
  input.cases[0].variants=[{id:'dark',width:320,height:240,theme:'dark',globals:'theme:dark',args:'sample:static',themeReady:'#theme-dark'}];
  const file=path.join(dir,'network.json');await writeFile(file,JSON.stringify(input));
  const out=path.join(dir,'network');const result=await cli('capture',file,out);
  assert.equal(result.code,1,result.stdout+'\n'+result.stderr);
  const report=JSON.parse(await readFile(path.join(out,'report.json')));
  assert.ok(report.views.filter(v=>v.id==='stable').every(v=>v.status==='ready'));
  for(const id of cases.slice(1)) assert.ok(report.views.filter(v=>v.id===id).every(v=>v.status==='unverified'&&v.error),id+JSON.stringify(report.views.filter(v=>v.id===id)));
  assert.ok(report.views.filter(v=>v.id==='unstable').every(v=>/unstable/.test(v.error)));
  assert.equal(externalRequests,0,'even other loopback ports are forbidden');
  assert.equal(backendRequests,0,'no mutations or streaming backend channels');
  assert.deepEqual(report.inventory,input.cases,'failures never trim declared coverage');
  assert.equal(report.views.length,cases.length*2+1);
  assert.match(report.views.find(v=>v.variant.id==='dark').storyPath,/args=sample%3Astatic&globals=theme%3Adark/);
  assert.ok(!JSON.stringify(report).includes(dir),'reports do not expose source roots');
});


test('source selection and index discovery fail closed before a browser or output exists', async t=>{
  const {dir,input,inputFile,server}=await fixture(t);
  await symlink(path.join(dir,'view.js'),path.join(dir,'linked.js'));
  await mkdir(path.join(dir,'sub'));await writeFile(path.join(dir,'sub','nested.js'),'safe text');
  await symlink(path.join(dir,'sub'),path.join(dir,'linked-dir'));
  const viaParent={...input,sourceRoot:path.join(dir,'linked-dir','..','linked-dir'),sources:['nested.js']};
  await assert.rejects(readSources(viaParent));
  // A link in an ancestor is just as unsafe as a linked leaf.
  await mkdir(path.join(dir,'sub','deep'));await writeFile(path.join(dir,'sub','deep','view.js'),'safe text');
  const viaAncestor={...input,sourceRoot:path.join(dir,'linked-dir','deep'),sources:['view.js']};
  await assert.rejects(readSources(viaAncestor));
  for(const sources of [['linked.js'],['.env'],['../view.js']]) {
    await writeFile(inputFile,JSON.stringify({...input,sources}));
    const out=path.join(dir,'blocked-'+sources[0].replaceAll(/[^a-z]/g,''));
    assert.equal((await cli('capture',inputFile,out)).code,2);
    await assert.rejects(readFile(path.join(out,'report.json')));
  }
  await writeFile(inputFile,JSON.stringify(input));
  server.extra=(req,res)=>{if(req.url==='/index.json'){res.end('{"entries":{}}');return true;}return false;};
  assert.equal((await cli('capture',inputFile,path.join(dir,'missing-story'))).code,2);
});


test('an unavailable explicit browser is a prerequisite failure, never a pass or implicit fallback', async t=>{
  const {dir,inputFile}=await fixture(t),previous=process.env.CHROME_PATH;
  try {
    process.env.CHROME_PATH=path.join(dir,'not-an-installed-browser');
    const result=await cli('capture',inputFile,path.join(dir,'no-browser'));
    assert.equal(result.code,2);assert.match(result.json.error,/No installed browser/);
    await assert.rejects(readFile(path.join(dir,'no-browser/report.json')));
  } finally {if(previous===undefined) delete process.env.CHROME_PATH;else process.env.CHROME_PATH=previous;}
});
