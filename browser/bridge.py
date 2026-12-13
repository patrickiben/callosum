import os, sys, json, runpy, io, contextlib, subprocess, traceback, base64, shutil
from pathlib import Path
sys.dont_write_bytecode=True
sys.path[:0]=['/app/toolkit_app','/app/crossfield']
os.chdir('/app')
if not sys.executable: sys.executable='/bin/python'
def exclusive_link(src,dst):
    with open(src,'rb') as f,open(dst,'xb') as g: shutil.copyfileobj(f,g)
os.link=exclusive_link
# Only dispatch the bundled tools in the browser. No user path or input is executable.
programs={str(Path('/app/toolkit_app')/name) for name in ('result_trace.py','vault_blend.py','vault_similar.py','vault_connect.py')}
def embedded(argv,cwd=None,**opts):
    args=list(map(str,argv))
    if args[0]=='git': return subprocess.CompletedProcess(args,127,'','Git is unavailable offline.')
    if args[0]!=sys.executable: raise OSError('This action needs a desktop tool.')
    if args[1:]==['--version']:return subprocess.CompletedProcess(args,0,sys.version,'')
    i=1
    while i<len(args) and args[i] in ('-I','-B'): i+=1
    if i>=len(args) or args[i] not in programs: raise OSError('Only built-in browser tools can run here.')
    before=(os.getcwd(),sys.argv,sys.path[:])
    out,err=io.StringIO(),io.StringIO()
    code=0
    try:
        os.chdir(cwd or before[0])
        sys.argv=args[i:]
        with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            try:runpy.run_path(args[i],run_name='__main__')
            except SystemExit as exc:
                code=exc.code if isinstance(exc.code,int) else int(exc.code is not None)
                if code and type(exc.code)!=int:print(exc.code,file=err)
    finally:
        os.chdir(before[0]); sys.argv=before[1];sys.path[:]=before[2]
    if code and not opts.get('capture_output'):print(err.getvalue(),file=sys.stderr)
    return subprocess.CompletedProcess(args,code,out.getvalue(),err.getvalue())
subprocess.run=embedded
import studio
store=Path('/work')
store.mkdir(exist_ok=True)
def restore(place,entries):
    for name,data in entries.items():
        p=place/name
        if not name or p.resolve()!=p or place not in p.parents:raise ValueError('Invalid workspace path.')
        p.parent.mkdir(parents=True,exist_ok=True)
        if data is None:p.mkdir(exist_ok=True)
        else:p.write_bytes(base64.b64decode(data,validate=True))
def snapshot():
    return json.dumps({p.relative_to(store).as_posix():None if p.is_dir() else base64.b64encode(p.read_bytes()).decode() for p in sorted(store.rglob('*'))},separators=(',',':'))
def setup(saved):
    global app
    restore(store,json.loads(saved))
    app=studio.Studio(store)
def request(op,body):
    try:
        value=app.action(op,json.loads(body),None)
        return json.dumps(value,allow_nan=False,ensure_ascii=False)
    except (Exception,SystemExit) as e:
        traceback.print_exc()
        return json.dumps(dict(error=str(e) or type(e).__name__))
