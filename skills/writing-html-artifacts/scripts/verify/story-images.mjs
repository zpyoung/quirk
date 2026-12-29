// Shared, bounded wire/bundle validation and lossless RGBA comparison.
import {createHash} from 'node:crypto';
import {lstat, readFile, realpath} from 'node:fs/promises';
import path from 'node:path';
import {isDeepStrictEqual} from 'node:util';
import {TextDecoder} from 'node:util';
import {PNG} from 'pngjs';

export const ID = /^[a-z0-9-]{1,40}$/;
const DIGEST = /^[a-f0-9]{64}$/;
export const DEFAULTS = [
  {id:'desktop',width:1440,height:900,theme:'default'},
  {id:'mobile',width:390,height:844,theme:'default'},
];
export function requireThat(ok, message) { if (!ok) throw new Error(message); }
export const hash = bytes => createHash('sha256').update(bytes).digest('hex');
export const equal = isDeepStrictEqual;
export function object(value, required, optional=[]) {
  requireThat(value && typeof value==='object' && !Array.isArray(value), 'Expected an object');
  requireThat(required.every(k=>Object.hasOwn(value,k)) && Object.keys(value).every(k=>required.includes(k)||optional.includes(k)), 'Invalid object fields');
}
export function text(value, name, max=1000) {
  requireThat(typeof value==='string' && value.trim().length>0 && value.length<=max && !/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(value), `Invalid ${name}`);
}
export function id(value) {requireThat(typeof value==='string'&&ID.test(value),'Invalid ID');}
export function origin(value) {
  requireThat(typeof value==='string' && /^http:\/\/127\.0\.0\.1:[0-9]{1,5}$/.test(value), 'Origin must be http://127.0.0.1:PORT');
  const port=Number(value.split(':').at(-1));
  requireThat(port>=1&&port<=65535,'Invalid origin port');
  return new URL(value).origin;
}
function privateValue(value) {
  return /(?:password|passwd|secret|token|authorization|api[_-]?key|credential)\s*[:=]/i.test(value) || /[a-z]+:\/\/[^\s/]*@/i.test(value);
}
export function sourcePath(value) {
  text(value,'source path',300);
  requireThat(!path.isAbsolute(value)&&!value.includes('\\')&&!/[?#:%]/.test(value), 'Unsafe source path');
  const parts=value.split('/');
  requireThat(parts.every(p=>p&&p!=='.'&&p!=='..'&&!p.startsWith('.')&&!/^(?:node_modules|vendor|dist|build)$/i.test(p)), 'Unsafe source path');
  requireThat(!/(?:^|[\/._-])(?:env|secrets?|credentials?|tokens?|passwords?|id_rsa|id_ed25519|private[-_]?key)(?:[\/._-]|$)|\.(?:pem|key|p12|pfx|keystore)$/i.test(value), 'Protected source path');
}
export async function safeFile(root, relative, max=4*1024*1024) {
  const base=path.resolve(root);
  requireThat((await lstat(base)).isDirectory()&&!(await lstat(base)).isSymbolicLink()&&await realpath(base)===base,'Unsafe directory');
  let current=base;
  for (const part of relative.split('/')) {
    requireThat(part&&part!=='.'&&part!=='..'&&!part.includes('\\'),'Unsafe file path');
    current=path.join(current,part);
    requireThat(!(await lstat(current)).isSymbolicLink(),'Symlinks are not allowed');
  }
  const stat=await lstat(current);
  requireThat(stat.isFile()&&stat.size<=max,'File missing or too large');
  const resolved=await realpath(current), resolvedRoot=await realpath(base);
  requireThat(resolved.startsWith(resolvedRoot+path.sep),'Path escapes root');
  const bytes=await readFile(current);
  requireThat(bytes.length<=max,'File too large');
  return bytes;
}
export function decodeText(bytes) {
  let value;
  try {value=new TextDecoder('utf-8',{fatal:true}).decode(bytes);} catch {throw new Error('Source must be UTF-8 text');}
  requireThat(!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(value),'Binary source is not allowed');
  return value;
}
export async function jsonFile(file, max=4*1024*1024) {
  return JSON.parse(decodeText(await safeFile(path.dirname(path.resolve(file)),path.basename(file),max)));
}
export function validateVariant(v) {
  object(v,['id','width','height','theme'],['args','globals','themeReady']);id(v.id);text(v.theme,'theme',100);
  requireThat(Number.isInteger(v.width)&&Number.isInteger(v.height)&&v.width>0&&v.height>0&&v.width<=4096&&v.height<=4096&&v.width*v.height<=16_000_000,'Invalid viewport');
  for (const key of ['args','globals','themeReady']) if (key in v) text(v[key],key,2000);
  requireThat(!privateValue(v.args||'')&&!privateValue(v.globals||''),'Credentials are not allowed');
  if(v.theme!=='default') requireThat(Boolean(v.globals)&&Boolean(v.themeReady),'Non-default themes require globals and themeReady');
}
export function expand(cases) {
  requireThat(Array.isArray(cases)&&cases.length>0&&cases.length<=100,'Invalid inventory');
  const ids=new Set(), names=new Set(), views=[];
  for(const c of cases) {
    object(c,['id','screen','state','storyId','ready','proposed'],['variants']);id(c.id);
    text(c.screen,'screen',200);text(c.state,'state',200);text(c.ready,'ready',1000);
    requireThat(typeof c.storyId==='string'&&/^[a-zA-Z0-9_-]{1,200}$/.test(c.storyId),'Invalid story ID');
    requireThat(Array.isArray(c.proposed)&&c.proposed.length<=100,'Invalid proposed components');c.proposed.forEach(s=>text(s,'proposed',200));
    const name=JSON.stringify([c.screen,c.state]);
    requireThat(!ids.has(c.id)&&!names.has(name),'Duplicate case or screen/state');ids.add(c.id);names.add(name);
    if('variants' in c) requireThat(Array.isArray(c.variants)&&c.variants.length<=20,'Invalid variants');
    const requested=c.variants||[], seen=new Set();
    for(const v of requested) {
      validateVariant(v);requireThat(!seen.has(v.id),'Duplicate variant ID');seen.add(v.id);
    }
    const explicitDefaults=requested.filter(v=>DEFAULTS.some(d=>d.id===v.id));
    requireThat(explicitDefaults.length===0||explicitDefaults.length===DEFAULTS.length,'Explicit defaults must include desktop and mobile');
    for(const v of explicitDefaults) {
      const required=DEFAULTS.find(d=>d.id===v.id);
      requireThat(v.width===required.width&&v.height===required.height&&v.theme===required.theme,'Invalid default coverage');
    }
    const variants=[...DEFAULTS.map(d=>requested.find(v=>v.id===d.id)||d),...requested.filter(v=>!DEFAULTS.some(d=>d.id===v.id))];
    for(const v of variants) {
      views.push({id:c.id,screen:c.screen,state:c.state,storyId:c.storyId,ready:c.ready,proposed:c.proposed,variant:v,storyPath:storyPath(c.storyId,v)});
    }
  }
  requireThat(views.length<=500,'Too many views');return views;
}
export function storyPath(storyId,v) {
  const query=new URLSearchParams({id:storyId,viewMode:'story'});
  if(v.args) query.set('args',v.args);if(v.globals) query.set('globals',v.globals);
  return '/iframe.html?'+query.toString();
}
export function validateReview(input) {
  object(input,['revision','origin','sourceRoot','sources','cases']);id(input.revision);origin(input.origin);
  text(input.sourceRoot,'sourceRoot',4096);
  requireThat(Array.isArray(input.sources)&&input.sources.length>0&&input.sources.length<=100,'Explicit sources are required');
  const seen=new Set();for(const s of input.sources) {sourcePath(s);requireThat(!seen.has(s),'Duplicate source');seen.add(s);}
  return expand(input.cases);
}
export async function readSources(input) {
  let size=0;const result=[];
  for(const file of input.sources) {
    const bytes=await safeFile(input.sourceRoot,file,2*1024*1024);size+=bytes.length;
    requireThat(size<=10*1024*1024,'Sources too large');
    const source=decodeText(bytes);
    safeSourceText(source);
    result.push({path:file,text:source});
  }
  return result;
}
function safeSourceText(source) {
  requireThat(!/-----BEGIN [A-Z ]*PRIVATE KEY-----|\b[A-Z_-]*(?:SECRET|PASSWORD|PASSWD|TOKEN|AUTHORIZATION|CREDENTIAL|API[_-]?KEY)[A-Z_-]*[\"']?\s*[:=]\s*(?:[\"'][^\"'\s]+[\"']|[A-Za-z0-9_+\/-]{8,}(?:\s|$))|\b(?:gh[pousr]_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16}|sk_live_[A-Za-z0-9]{16,})\b/i.test(source)&&!/[a-z]+:\/\/[^\s/]*:[^\s/]*@/i.test(source),'Credential material is not allowed');
}
export function validateSources(sources) {
  requireThat(Array.isArray(sources)&&sources.length>0&&sources.length<=100,'Invalid sources');
  const seen=new Set();let bytes=0;
  for(const entry of sources) {object(entry,['path','text']);sourcePath(entry.path);requireThat(!seen.has(entry.path),'Duplicate source');seen.add(entry.path);requireThat(typeof entry.text==='string','Invalid source text');decodeText(Buffer.from(entry.text));safeSourceText(entry.text);requireThat(Buffer.byteLength(entry.text)<=2*1024*1024,'Source too large');bytes+=Buffer.byteLength(entry.text);}
  requireThat(bytes<=10*1024*1024,'Sources too large');
}
export function productPath(value) {
  text(value,'product path',4000);
  requireThat(value.startsWith('/')&&!value.startsWith('//')&&!/[\\#\s]/.test(value),'Unsafe product path');
  const decoded=decodeURIComponent(value);
  requireThat(!/[\x00-\x1f\\]/.test(decoded)&&!decoded.startsWith('//')&&!decoded.split(/[/?]/).some(p=>p==='.'||p==='..')&&!privateValue(decoded),'Unsafe product path');
  const url=new URL(value,'http://127.0.0.1:1234');
  requireThat(url.origin==='http://127.0.0.1:1234'&&url.pathname+url.search===value,'Noncanonical product path');
}
export function validateApp(input, views, revision) {
  object(input,['revision','origin','routes']);id(input.revision);origin(input.origin);
  requireThat(input.revision!==revision,'Revision must be fresh');
  requireThat(Array.isArray(input.routes)&&input.routes.length===views.length,'Supply exactly one route per approved pair');
  const pairs=new Set(views.map(pair)),seen=new Set();
  for(const r of input.routes) {
    object(r,['id','variant','path','ready']);id(r.id);id(r.variant);productPath(r.path);text(r.ready,'ready',1000);
    const key=pair(r);requireThat(pairs.has(key)&&!seen.has(key),'Unknown or duplicate app route');seen.add(key);
    requireThat(!new URL(r.path,input.origin).pathname.endsWith('/iframe.html'),'Compare the app route, not Storybook');
  }
}
export const pair = v => `${v.id}/${typeof v.variant==='string'?v.variant:v.variant.id}`;
export function decodePNG(bytes) {
  requireThat(Buffer.isBuffer(bytes)&&bytes.length>=24&&bytes.length<=64*1024*1024,'Invalid PNG');
  requireThat(bytes.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10])),'Invalid PNG signature');
  const w=bytes.readUInt32BE(16),h=bytes.readUInt32BE(20);
  requireThat(w>0&&h>0&&w<=4096&&h<=4096&&w*h<=16_000_000,'Invalid image dimensions');
  return PNG.sync.read(bytes,{checkCRC:true});
}
export function comparePNG(expectedBytes, actualBytes) {
  const expected=decodePNG(expectedBytes),actual=decodePNG(actualBytes);
  const width=Math.max(expected.width,actual.width),height=Math.max(expected.height,actual.height);
  const diff=new PNG({width,height});let changedPixels=0;
  for(let y=0;y<height;y++) for(let x=0;x<width;x++) {
    const e=(y*expected.width+x)*4,a=(y*actual.width+x)*4,i=(y*width+x)*4;
    const different=x>=expected.width||y>=expected.height||x>=actual.width||y>=actual.height||[0,1,2,3].some(c=>expected.data[e+c]!==actual.data[a+c]);
    if(different) {changedPixels++;diff.data.set([255,0,100,255],i);} else {
      const grey=Math.round((actual.data[a]+actual.data[a+1]+actual.data[a+2])/3);
      diff.data.set([grey,grey,grey,100],i);
    }
  }
  return {changedPixels,diff:changedPixels?PNG.sync.write(diff):undefined};
}
export function validateReport(report) {
  object(report,['v','revision','mode','origin','environment','inventory','views']);requireThat(report.v===1,'Invalid report version');id(report.revision);origin(report.origin);text(report.environment,'environment',2000);
  requireThat(['review','compare'].includes(report.mode),'Invalid report mode');
  const expected=expand(report.inventory);
  requireThat(Array.isArray(report.views)&&report.views.length===expected.length,'Incomplete coverage');
  const seen=new Set();
  for(const v of report.views) {
    object(v,['id','screen','state','storyId','ready','proposed','variant','storyPath','status'],['error','expected','actual','diff','changedPixels']);
    const key=pair(v),metadata=expected.find(row=>pair(row)===key);requireThat(metadata&&!seen.has(key),'Unknown or duplicate view');seen.add(key);
    for(const k of Object.keys(metadata)) requireThat(equal(v[k],metadata[k]),'Mismatched view metadata');
    const allowed=report.mode==='review'?['ready','unverified']:['match','changed','unverified'];requireThat(allowed.includes(v.status),'Invalid view status');
    for(const k of ['expected','actual','diff']) if(k in v) requireThat(typeof v[k]==='string'&&DIGEST.test(v[k]),'Invalid image digest');
    if(v.status==='unverified') {text(v.error,'capture error');requireThat(!('diff' in v)&&!('changedPixels' in v),'Invalid failure evidence');}
    else {requireThat(!('error' in v)&&Boolean(v.expected),'Missing expected image');}
    if(report.mode==='review') requireThat(!('actual' in v)&&!('diff' in v)&&!('changedPixels' in v),'Invalid review evidence');
    else {
      requireThat(Boolean(v.expected),'Comparison requires baseline');
      if(v.status!=='unverified') requireThat(Boolean(v.actual)&&Number.isSafeInteger(v.changedPixels)&&v.changedPixels>=0,'Invalid comparison evidence');
      if(v.status==='match') requireThat(v.changedPixels===0&&!('diff' in v),'Invalid match evidence');
      if(v.status==='changed') requireThat(v.changedPixels>0&&Boolean(v.diff),'Missing change evidence');
    }
  }
  return report;
}
export async function approvedBundle(dir) {
  const reportBytes=await safeFile(dir,'report.json');const sourcesBytes=await safeFile(dir,'sources.json',12*1024*1024);
  const receipt=JSON.parse(decodeText(await safeFile(dir,'approval.json')));
  requireThat(receipt&&receipt.v===1&&Array.isArray(receipt.threads),'Invalid approval record');id(receipt.revision);
  requireThat(receipt.reportSha256===hash(reportBytes)&&receipt.sourcesSha256===hash(sourcesBytes),'Approval hash mismatch');
  const report=validateReport(JSON.parse(decodeText(reportBytes)));validateSources(JSON.parse(decodeText(sourcesBytes)));
  requireThat(receipt.revision===report.revision&&report.mode==='review'&&report.views.every(v=>v.status==='ready'),'Approval requires a complete ready review');
  const images=new Map();
  for(const v of report.views) {
    if(!images.has(v.expected)) {const bytes=await safeFile(dir,`images/${v.expected}.png`,64*1024*1024);requireThat(hash(bytes)===v.expected,'Image digest mismatch');images.set(v.expected,bytes);}
    const png=decodePNG(images.get(v.expected));requireThat(png.width===v.variant.width&&png.height===v.variant.height,'Image viewport mismatch');
  }
  return {report,images,receipt};
}
export function validateAmendment(current,previous,updated) {
  requireThat(current.revision!==previous.revision,'Scoped approval requires a new revision');
  requireThat(Array.isArray(updated)&&updated.length>0,'Updated pairs are required');const changes=new Set();
  const now=new Map(current.views.map(v=>[pair(v),v])),before=new Map(previous.views.map(v=>[pair(v),v]));
  requireThat(equal([...now.keys()].sort(),[...before.keys()].sort()),'Scoped approval must retain every pair');
  for(const p of updated) {object(p,['id','variant']);id(p.id);id(p.variant);const key=pair(p);requireThat(now.has(key)&&!changes.has(key),'Invalid updated pair');changes.add(key);}
  for(const [key,v] of now) if(!changes.has(key)) requireThat(equal(v,before.get(key))&&current.environment===previous.environment,'Unchanged targets or conditions were altered');
}
