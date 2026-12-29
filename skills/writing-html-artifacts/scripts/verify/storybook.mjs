#!/usr/bin/env node
/** Immutable local story capture and exact built-app comparison. Never installs a browser. */
import {existsSync} from 'node:fs';
import {mkdir, writeFile, lstat} from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {pathToFileURL} from 'node:url';
import http from 'node:http';
import {chromium} from 'playwright-core';
import {approvedBundle, comparePNG, decodeText, hash, jsonFile, origin, pair, readSources, requireThat, validateAmendment, validateApp, validateReport, validateReview} from './story-images.mjs';

const TIMEOUT=10000;
export async function launchBrowser() {
  const candidates=process.env.CHROME_PATH?[{executablePath:process.env.CHROME_PATH}]:[{channel:'chrome'},{channel:'msedge'}];
  const bundled=chromium.executablePath();
  if(!process.env.CHROME_PATH&&existsSync(bundled)) candidates.push({executablePath:bundled});
  for(const options of candidates) {
    try {return await chromium.launch({headless:true,timeout:30000,...options,args:['--disable-background-networking','--disable-component-update','--no-proxy-server']});} catch { /* Try installed candidates only. */ }
  }
  throw new Error('No installed browser is available; no capture was verified');
}
function environment(browser) {
  return `browser=${browser.version()}; OS=${os.platform()} ${os.release()} ${os.arch()}; locale=en-US; timezone=UTC; deviceScaleFactor=1; reducedMotion=reduce; colorScheme=light; forcedColors=none`;
}
async function indexAt(base) {
  // No redirects, proxies, cookies, DNS, or external connections, even for index discovery.
  return new Promise((resolve,reject)=>{
    const req=http.get(new URL('/index.json',base),{agent:false,headers:{'Cache-Control':'no-store'}},res=>{
      if(res.statusCode!==200) {res.resume();reject(new Error('Story index is unavailable'));return;}
      let size=0;const chunks=[];
      res.on('data',b=>{size+=b.length;if(size>4*1024*1024) req.destroy(new Error('Story index too large'));else chunks.push(b);});
      res.on('end',()=>{try {resolve(JSON.parse(decodeText(Buffer.concat(chunks))));} catch {reject(new Error('Invalid story index'));}});
      res.on('error',()=>reject(new Error('Story index failed')));
    });
    req.setTimeout(TIMEOUT,()=>req.destroy(new Error('Story index timed out')));
    req.on('error',()=>reject(new Error('Story index is unavailable')));
  });
}
async function ensureNewOutput(out, protectedPaths) {
  const absolute=path.resolve(out);
  requireThat(!protectedPaths.some(p=>{const target=path.resolve(p);return absolute===target||target.startsWith(absolute+path.sep);}), 'Output overlaps an input');
  // Existing parents may not be symlinks. Never mkdir through an unexpected link.
  let parent=path.dirname(absolute);
  while(true) {const stat=await lstat(parent);requireThat(stat.isDirectory()&&!stat.isSymbolicLink(),'Unsafe output parent');if(parent===path.dirname(parent)) break;parent=path.dirname(parent);}
  await mkdir(absolute);await mkdir(path.join(absolute,'images'));return absolute;
}
async function saveImage(out,bytes) {
  const digest=hash(bytes),file=path.join(out,'images',digest+'.png');
  try {await writeFile(file,bytes,{flag:'wx',mode:0o444});} catch(e) {if(e.code!=='EEXIST') throw e;}
  return digest;
}
async function settled(page) {
  await page.evaluate(async()=>{
    await document.fonts.ready;
    // Static Storybook can contain hidden, lazy manager splash images. Only
    // product pixels in this viewport need decoding; all requests remain guarded.
    const images=[...document.images].filter(img=>{
      const r=img.getBoundingClientRect();
      return img.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})&&r.width>0&&r.height>0&&r.bottom>0&&r.right>0&&r.top<innerHeight&&r.left<innerWidth;
    });
    await Promise.all(images.map(img=>img.decode()));
    if(document.fonts.status!=='loaded'||[...document.fonts].some(f=>f.status==='error')||images.some(img=>!img.complete||!img.naturalWidth)) throw new Error('Assets unresolved');
  });
}
export async function captureView(browser,base,view,route) {
  const context=await browser.newContext({viewport:{width:view.variant.width,height:view.variant.height},locale:'en-US',timezoneId:'UTC',deviceScaleFactor:1,reducedMotion:'reduce',colorScheme:'light',forcedColors:'none',serviceWorkers:'block',acceptDownloads:false,permissions:[],httpCredentials:undefined});
  context.setDefaultTimeout(TIMEOUT);context.setDefaultNavigationTimeout(TIMEOUT);
  let problem=null;const fail=reason=>{problem ||= reason;};
  const timer=setTimeout(()=>{fail('Capture deadline exceeded');void context.close();},22000);
  const allowed=origin(base);const intended=new URL(route.path,base).href;
  let primary;
  try {
    await context.route('**/*',async handler=>{
      const request=handler.request();let url;
      try {url=new URL(request.url());} catch {fail('Blocked unsafe request');await handler.abort();return;}
      const headers=request.headers();
      if(url.origin!==allowed||url.username||url.password||request.redirectedFrom()||headers.authorization||headers.cookie||!['GET','HEAD'].includes(request.method())) {
        fail('Blocked external, credentialed or redirected request');await handler.abort();return;
      }
      if(request.isNavigationRequest()&&(request.frame()!==primary?.mainFrame()||url.href!==intended)) {
        fail('Blocked unexpected navigation or frame');await handler.abort();return;
      }
      // Chromium can follow redirects without re-entering a route handler. Fetch exactly
      // one hop, then fulfill only a non-redirected response; never use continue here.
      try {
        const response=await handler.fetch({maxRedirects:0,timeout:TIMEOUT});
        if(response.status()>=300&&response.status()<400) {fail('Blocked redirect');await handler.abort();return;}
        if(response.headers()['set-cookie']) {fail('Credential-setting response blocked');await handler.abort();return;}
        await handler.fulfill({response});
      } catch {fail('Required request failed');await handler.abort().catch(()=>{});}
    });
    await context.routeWebSocket('**/*',socket=>{fail('Blocked socket');socket.close();});
    await context.addInitScript(()=>{
      // EventSource and worker channels must not open additional backend connections.
      const blocked=()=>{window.dispatchEvent(new Event('quirk-blocked-channel'));throw new Error('Network channel blocked');};
      Object.defineProperty(window,'EventSource',{value:class {constructor(){blocked();}}});
      Object.defineProperty(window,'Worker',{value:class {constructor(){blocked();}}});
      Object.defineProperty(window,'SharedWorker',{value:class {constructor(){blocked();}}});
      for(const name of ['WebSocket','WebTransport','RTCPeerConnection','webkitRTCPeerConnection']) {
        Object.defineProperty(window,name,{value:class {constructor(){blocked();}}});
      }
    });
    primary=await context.newPage();
    await primary.exposeFunction('__quirkBlockedChannel',()=>fail('Blocked background channel'));
    await context.addInitScript(()=>window.addEventListener('quirk-blocked-channel',()=>window.__quirkBlockedChannel()));
    context.on('page',popup=>{if(popup!==primary) {fail('Blocked popup');void popup.close();}});
    primary.on('download',download=>{fail('Blocked download');void download.cancel();});
    primary.on('response',response=>{
      if(response.headers()['set-cookie']) fail('Credential-setting response blocked');
      if(response.status()>=300&&response.status()<400) fail('Redirected asset or page');
      else if(response.status()>=400) fail('Required asset failed');
    });
    primary.on('requestfailed',()=>fail('Required request failed'));
    primary.on('pageerror',()=>fail('Page script failed'));
    primary.on('framenavigated',frame=>{if(frame===primary.mainFrame()&&frame.url()!==intended) fail('Wrong final URL');});
    const response=await primary.goto(intended,{waitUntil:'networkidle'});
    if(!response||!response.ok()) throw new Error('Page unavailable');
    if(problem) return {error:problem};
    await primary.locator(route.ready).first().waitFor({state:'visible'});
    if(view.variant.themeReady) await primary.locator(view.variant.themeReady).first().waitFor({state:'visible'});
    await settled(primary);
    if(primary.url()!==intended) throw new Error('Wrong final URL');
    if(problem) return {error:problem};
    const first=await primary.screenshot({type:'png',fullPage:false,animations:'allow',caret:'hide',timeout:TIMEOUT});
    await primary.waitForTimeout(300);
    await settled(primary);
    const actual=await primary.screenshot({type:'png',fullPage:false,animations:'allow',caret:'hide',timeout:TIMEOUT});
    if(primary.url()!==intended) return {error:'Wrong final URL'};
    if(problem) return {error:problem};
    if(comparePNG(first,actual).changedPixels!==0) return {error:'Viewport is unstable'};
    if(!await primary.locator(route.ready).first().isVisible()||(view.variant.themeReady&&!await primary.locator(view.variant.themeReady).first().isVisible())) return {error:'Named state or theme lost readiness'};
    return {bytes:actual};
  } catch {
    // Do not serialize browser exceptions: they contain paths, URLs, and sometimes credentials.
    return {error:problem||'Named state, theme, fonts or images did not become ready within the capture deadline'};
  } finally {clearTimeout(timer);await context.close();}
}
export async function run(args) {
  const [mode,...rest]=args;
  requireThat(mode==='capture'||mode==='compare','Usage: storybook.mjs capture INPUT OUT | compare APPROVED APP OUT [--previous PRIOR --updated PAIRS]');
  let input, views, sources, baseline, outArg, inputFile, approvedDir, amendment;
  if(mode==='capture') {
    requireThat(rest.length===2,'Usage: storybook.mjs capture INPUT OUT');[inputFile,outArg]=rest;
    input=await jsonFile(inputFile);views=validateReview(input);sources=await readSources(input);
    const index=await indexAt(input.origin), entries=index.entries||index.stories;
    requireThat(entries&&typeof entries==='object','Invalid Storybook index');
    for(const view of views) requireThat(Object.hasOwn(entries,view.storyId)&&entries[view.storyId].id===view.storyId&&entries[view.storyId].type==='story','Story ID is missing from the local index');
  } else {
    requireThat(rest.length===3||(rest.length===7&&rest[3]==='--previous'&&rest[5]==='--updated'),'Usage: storybook.mjs compare APPROVED APP OUT [--previous PRIOR --updated PAIRS]');
    [approvedDir,inputFile,outArg]=rest;baseline=await approvedBundle(approvedDir);views=baseline.report.views;
    input=await jsonFile(inputFile);validateApp(input,views,baseline.report.revision);
    if(rest.length===7) {
      const prior=await approvedBundle(rest[4]),updated=await jsonFile(rest[6]);
      requireThat(input.revision!==prior.report.revision,'Revision must be fresh');
      validateAmendment(baseline.report,prior.report,updated);
      amendment={previousRevision:prior.report.revision,approvedRevision:baseline.report.revision,updated};
    }
  }
  // Refuse existing destinations before launching a browser, including symlinks.
  try {await lstat(outArg);throw new Error('Output already exists');} catch(e) {if(e.code!=='ENOENT') throw e;}
  const browser=await launchBrowser();
  let deadline;
  try {
    // A hard upper bound also handles stalled browser protocol operations.
    deadline=setTimeout(()=>void browser.close(),Math.min(30*60*1000,30000+views.length*25000));
    const fingerprint=environment(browser);
    const out=await ensureNewOutput(outArg,[inputFile,...(approvedDir?[approvedDir]:[input.sourceRoot])]);
    const rows=[];
    for(const view of views) {
      console.error(`[${rows.length+1}/${views.length}] ${mode} ${view.id} ${view.variant.id} (${view.screen} / ${view.state}, ${view.variant.width}x${view.variant.height})`);
      const row={...view};delete row.status;delete row.error;
      if(mode==='compare') await saveImage(out,baseline.images.get(view.expected));
      if(mode==='compare'&&fingerprint!==baseline.report.environment) {row.status='unverified';row.error='Rendering environment differs from the approved capture';}
      else {
        const route=mode==='capture'?{path:view.storyPath,ready:view.ready}:input.routes.find(r=>pair(r)===pair(view));
        const result=await captureView(browser,input.origin,view,route);
        if(result.error) {row.status='unverified';row.error=result.error;}
        else if(mode==='capture') {row.status='ready';row.expected=await saveImage(out,result.bytes);}
        else {
          row.actual=await saveImage(out,result.bytes);
          const comparison=comparePNG(baseline.images.get(view.expected),result.bytes);
          row.changedPixels=comparison.changedPixels;row.status=comparison.changedPixels?'changed':'match';
          if(comparison.diff) row.diff=await saveImage(out,comparison.diff);
        }
      }
      rows.push(row);
    }
    const report={v:1,revision:input.revision,mode:mode==='capture'?'review':'compare',origin:mode==='capture'?input.origin:baseline.report.origin,environment:fingerprint,inventory:mode==='capture'?input.cases:baseline.report.inventory,views:rows};
    validateReport(report);
    if(mode==='capture') await writeFile(path.join(out,'sources.json'),JSON.stringify(sources,null,2)+'\n',{flag:'wx',mode:0o444});
    await writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx',mode:0o444});
    const failed=rows.filter(v=>v.status==='unverified'||v.status==='changed').length;
    return {code:failed?1:0,summary:{revision:input.revision,mode:report.mode,...(baseline?{approvedRevision:baseline.report.revision}:{}),...amendment,views:rows.length,ready:rows.filter(v=>v.status==='ready').length,match:rows.filter(v=>v.status==='match').length,changed:rows.filter(v=>v.status==='changed').length,unverified:rows.filter(v=>v.status==='unverified').length}};
  } finally {clearTimeout(deadline);await browser.close();}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href) {
  try {const result=await run(process.argv.slice(2));console.log(JSON.stringify(result.summary));process.exitCode=result.code;}
  catch(error) {console.log(JSON.stringify({error:publicError(error)}));process.exitCode=2;}
}
function publicError(error) {
  // Filesystem and browser errors can disclose protected roots. Keep only our own bounded messages.
  if(error.code||error instanceof SyntaxError||/\n|(?:[A-Za-z]:)?\/[A-Za-z]|https?:/.test(error.message)) return 'Invalid input, unsafe path, unavailable prerequisite or output already exists';
  return error.message.slice(0,300);
}
