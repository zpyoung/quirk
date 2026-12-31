#!/usr/bin/env node
/** Loopback-only static build server. Never changes a customer's dev server. */
import http from 'node:http';
import path from 'node:path';
import {lstat, realpath} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
import {decodeText, origin, requireThat, safeFile} from './story-images.mjs';

const MIME={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.mjs':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.json':'application/json; charset=utf-8','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.gif':'image/gif','.svg':'image/svg+xml','.ico':'image/x-icon','.woff':'font/woff','.woff2':'font/woff2','.ttf':'font/ttf','.otf':'font/otf','.avif':'image/avif','.wasm':'application/wasm'};
const MAX_ASSET_BYTES=64*1024*1024;
class InvalidStorybookBuild extends Error {}
function bridge(companion) {
  return `<script data-quirk-story-bridge>(function(){
    if(!location.hash.startsWith('#quirk='))return;
    let selector;try{selector=decodeURIComponent(location.hash.slice(7));}catch{return;}
    if(!selector||selector.length>1000)return;
    const target=${JSON.stringify(companion)};
    let initial=false,busy=false;
    async function tick(){
      if(busy)return;busy=true;
      try{
        if(!initial){
          const marker=document.querySelector(selector);
          if(!marker)return;
          const box=marker.getBoundingClientRect(),style=getComputedStyle(marker);
          if(!box.width||!box.height||style.visibility==='hidden'||style.display==='none')return;
          if(document.fonts.status!=='loaded'||[...document.fonts].some(f=>f.status==='error'))return;
          const images=[...document.images].filter(i=>{
            const r=i.getBoundingClientRect();
            return i.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})&&r.width>0&&r.height>0&&r.bottom>0&&r.right>0&&r.top<innerHeight&&r.left<innerWidth;
          });
          if(images.some(i=>!i.complete||!i.naturalWidth))return;
          await document.fonts.ready;
          await Promise.all(images.map(i=>i.decode()));
          initial=true;
        }
        const response=await fetch(location.pathname+location.search,{method:'HEAD',cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(2000)});
        if(response.ok)parent.postMessage({type:'quirk-story-ready',path:location.pathname+location.search},target);
      }catch{}finally{busy=false;}
    }
    tick();setInterval(tick,1000);
  })();</script>`;
}
export async function startPreview(directory,{port,companion}) {
  const canonicalCompanion=origin(companion);
  requireThat(Number.isInteger(port)&&port>=0&&port<=65535,'Invalid port');
  // Port zero is useful to callers/tests; the CLI requires an explicit nonzero port.
  const root=path.resolve(directory),stat=await lstat(root);
  requireThat(stat.isDirectory()&&!stat.isSymbolicLink(),'Static root must be a directory, not a symlink');
  requireThat(await realpath(root)===root,'Static root may not contain symlinks');
  for(const entry of ['index.html','iframe.html']) {
    const file=await lstat(path.join(root,entry)).catch(error=>{
      if(error.code!=='ENOENT') throw error;
      return null;
    });
    if(!file?.isFile()||file.size>MAX_ASSET_BYTES) {
      throw new InvalidStorybookBuild(`Storybook build is missing a usable ${entry}; build the full Storybook with its manager and canvas`);
    }
  }
  const policy="default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-src 'self'; worker-src 'none'; object-src 'none'; base-uri 'self'; form-action 'none'";
  const server=http.createServer(async(req,res)=>{
    const bound=server.address().port;
    const headers={
      'Content-Security-Policy':`${policy}; frame-ancestors ${canonicalCompanion}`,
      'Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Cache-Control':'no-store',
      'Permissions-Policy':'camera=(), microphone=(), geolocation=(), payment=(), usb=()',
      'Cross-Origin-Resource-Policy':'cross-origin',
    };
    const reject=code=>{res.writeHead(code,headers);res.end();};
    if(req.headers.host!==`127.0.0.1:${bound}`) {reject(403);return;}
    if(!['GET','HEAD'].includes(req.method)) {reject(405);return;}
    if(req.headers.authorization||req.headers.upgrade) {reject(403);return;}
    try {
      // Inspect the raw request target before URL parsing can normalize away traversal.
      requireThat(req.url?.startsWith('/')&&!req.url.startsWith('//')&&!/[\\#]/.test(req.url),'Unsafe target');
      const raw=req.url.split('?')[0],decoded=decodeURIComponent(raw);
      requireThat(!/[\x00-\x1f\x7f\\%]/.test(decoded),'Unsafe target');
      const parts=decoded.split('/').slice(1);
      requireThat(parts.every((p,i)=>p&&!p.startsWith('.')||p===''&&i===parts.length-1),'Protected path');
      const relative=parts.join('/')+(decoded.endsWith('/')?'index.html':'');
      const ext=path.extname(relative).toLowerCase();requireThat(Object.hasOwn(MIME,ext),'Unsupported asset');
      let bytes=await safeFile(root,relative,MAX_ASSET_BYTES);
      if(relative==='iframe.html') {
        const html=decodeText(bytes),script=bridge(canonicalCompanion);
        bytes=Buffer.from(/<\/body\s*>/i.test(html)?html.replace(/<\/body\s*>/i,()=>script+'</body>'):html+script);
        headers['Content-Security-Policy']=`${policy}; frame-ancestors 'self' ${canonicalCompanion}`;
      }
      res.writeHead(200,{...headers,'Content-Type':MIME[ext],'Content-Length':bytes.length});
      res.end(req.method==='HEAD'?undefined:bytes);
    } catch {reject(404);}
  });
  server.requestTimeout=10000;server.headersTimeout=10000;server.keepAliveTimeout=1000;
  server.on('upgrade',(_req,socket)=>socket.destroy());
  server.on('clientError',(_error,socket)=>socket.end('HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n'));
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(port,'127.0.0.1',resolve);});
  if(new URL(canonicalCompanion).port===String(server.address().port)) {await new Promise(resolve=>server.close(resolve));throw new Error('Preview and companion must have distinct origins');}
  return server;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    const [directory,portFlag,portValue,companionFlag,companion,...extra]=process.argv.slice(2);
    requireThat(directory&&portFlag==='--port'&&companionFlag==='--companion'&&!extra.length&&/^[0-9]{1,5}$/.test(portValue)&&Number(portValue)>=1,'Usage: story-preview.mjs STATIC_DIR --port PORT --companion ORIGIN');
    const server=await startPreview(directory,{port:Number(portValue),companion});
    console.log(JSON.stringify({host:'127.0.0.1',port:server.address().port,url:`http://127.0.0.1:${server.address().port}/`}));
    for(const signal of ['SIGTERM','SIGINT']) process.once(signal,()=>{server.closeAllConnections();server.close(()=>{process.exitCode=0;});});
  } catch(error) {
    console.log(JSON.stringify({error:error instanceof InvalidStorybookBuild?error.message:'Invalid static preview configuration, unsafe directory or unavailable port'}));
    process.exitCode=2;
  }
}
