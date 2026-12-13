let py,call,files;
async function openPackage(data) {
 const a=data.wasm,b=data.lib;
 self.fetch=async url=>{
    const key=String(url).split('/').pop();
    if(key==='pyodide.asm.wasm')return new Response(a,{headers:{'Content-Type':'application/wasm'}});
    if(key==='python_stdlib.zip')return new Response(b);
    throw Error('No external resources in offline mode.');
 };
 py=await globalThis.loadPyodide({indexURL:'https://embedded.invalid/',lockFileContents:data.lock,env:{HOME:'/home/local'}});
 const assets=JSON.parse(data.assets);
 for(const [name,content] of Object.entries(assets)){
     py.FS.mkdirTree(name.slice(0,name.lastIndexOf('/')));
     py.FS.writeFile(name,content,{encoding:'utf8'});
 }
 py.runPython(data.bridge);
 py.globals.get('setup')(data.saved);
 call=py.globals.get('request');files=py.globals.get('snapshot');
}
self.onmessage=async ({data})=>{
 try{
   if(data.wasm){ await openPackage(data); self.postMessage({ready:true});return }
   const response=call(data.op,data.body);
   self.postMessage({response,save:files()});
 }catch(e){self.postMessage({failure:String(e)})}
};
