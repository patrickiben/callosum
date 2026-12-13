(()=>{
 const demo = location.protocol !== 'file:';
 document.getElementById('demo').hidden = !demo;
 const read=k=>document.getElementById('embed-'+k).textContent;
 const revKey='callosum-public-v1-'+location.pathname.split('/').slice(0,-1).join('/')+'-';
 let db,worker,saved,halt='',pending;
 const warn=msg=>{let el=document.getElementById('storage-alert');if(!el){
 el=document.createElement('div');el.id='storage-alert';el.setAttribute('role','alert');el.style.cssText='padding:12px;text-align:center;background:#fff5d8;color:#392905;font:16px system-ui';document.body.prepend(el)}el.textContent=msg};
 function database(){
 return new Promise((resolve,reject)=>{
 const r=indexedDB.open('Callosum-public-v1',1);
 r.onupgradeneeded=()=>r.result.createObjectStore('files');
 r.onerror=()=>reject(r.error);r.onsuccess=()=>resolve(r.result);
 });
 }
 function load(){
 if(!db)return localStorage.getItem(revKey)||'{}';
 return new Promise((resolve,reject)=>{
 const t=db.transaction('files'),r=t.objectStore('files').get(revKey);
 t.oncomplete=()=>resolve(r.result||'{}');t.onabort=()=>reject(t.error);
 });
 }
 function persist(value){
 const conflict='This workspace changed in another tab. Reopen the file to use the newer version. Your last action was not saved.';
 if(!db){if((localStorage.getItem(revKey)||'{}')!==saved)throw Error(conflict);localStorage.setItem(revKey,value);return}
 return new Promise((resolve,reject)=>{
 const t=db.transaction('files','readwrite'),s=t.objectStore('files'),r=s.get(revKey);
 r.onsuccess=()=>{if((r.result||'{}')!==saved){reject(Error(conflict));t.abort()}else s.put(value,revKey)};
 t.oncomplete=()=>resolve();t.onabort=()=>reject(t.error||Error('Storage unavailable'));
 });
 }
 function dispatch(obj){
 return new Promise((resolve,reject)=>{
 worker.onerror=e=>reject(Error(e.message||'Could not open the embedded workspace.'));
 worker.onmessage=({data})=>data.failure?reject(Error(data.failure)):resolve(data);
 worker.postMessage(obj);
 });
 }
 async function boot(){
 if(!demo){try{db=await database()}catch{}}
 saved=demo?'{}':await load();
 // Use the original, digest-pinned npm archive. The builder checks every offset.
 const stream=new Response(Uint8Array.from(atob(read('runtime')),c=>c.charCodeAt(0))).body.pipeThrough(new DecompressionStream('gzip'));
 const bundle=new Uint8Array(await new Response(stream).arrayBuffer());
 const ranges=JSON.parse(read('ranges'));
 const bytes=name=>bundle.slice(...ranges[name]);
 const source=name=>new TextDecoder().decode(bytes(name));
 const src=[source('pyodide.asm.js'),source('pyodide.js'),read('engine')].join('\n');
 let url;
 if(/AppleWebKit/.test(navigator.userAgent)&&!/(Chrome|Chromium|Edg)\//.test(navigator.userAgent)){
   const port={postMessage:value=>worker.onmessage({data:value})};
   worker={postMessage:data=>port.onmessage({data})};
   new Function('self','fetch',src)(port,(...args)=>port.fetch(...args));
 } else {
   url=URL.createObjectURL(new Blob([src],{type:'text/javascript'}));worker=new Worker(url);
 }
 await dispatch({saved,wasm:bytes('pyodide.asm.wasm'),lib:bytes('python_stdlib.zip'),assets:read('assets'),lock:source('pyodide-lock.json'),bridge:read('bridge')});
 if(url)URL.revokeObjectURL(url);
 }
 async function action(op,body){
 if(halt)return {error:halt};
 try{
  const r=await dispatch({op,body});
  const result=JSON.parse(r.response);
  if(!demo && saved!==r.save) {
   try{await persist(r.save);saved=r.save}catch(e){halt='Save failed. '+e.message;warn(halt);return {error:halt}}
  }
  return result;
 }catch(e){halt=e.message;warn(halt);return {error:halt}}
 }
 // Serialize requests so a late response cannot overwrite a newer action.
 window.callosum = {
  async open() {
   pending=boot();
   await pending;
  },
  async request(op, data) {
   const next=pending.then(()=>action(op,JSON.stringify(data)));
   pending=next.then(()=>{});
   const result=await next;
   if(result.error)throw Error(result.error);
   return result;
  }
 };
})();
