import os, sys, json, runpy, io, contextlib, subprocess, traceback, base64, shutil, hashlib
from pathlib import Path
sys.dont_write_bytecode=True
sys.path[:0]=['/app/research_app','/app/toolkit_app','/app/crossfield']
os.chdir('/app')
if not sys.executable: sys.executable='/bin/python'
def exclusive_link(src,dst):
    with open(src,'rb') as f,open(dst,'xb') as g: shutil.copyfileobj(f,g)
os.link=exclusive_link
# Only dispatch the bundled tools in the browser. No user path or input is executable.
programs={str(Path('/app/toolkit_app')/name) for name in ('result_trace.py','vault_blend.py','vault_similar.py','vault_connect.py','match_blind.py')}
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
import research_studio
store=Path('/work')
store.mkdir(exist_ok=True)
ACCEPTED_FORMATS=('callosum-research-workspace/1','callosum-workspace/1')
def restore(place,entries,max_bytes=50_000_000):
    if not isinstance(entries,dict) or len(entries)>20000:raise ValueError('Invalid backup entries.')
    total=0
    for name,data in entries.items():
        if not isinstance(name,str) or not name or name.startswith('/'):raise ValueError('Invalid workspace path.')
        p=place/name
        if p.resolve()!=p or place not in p.parents:raise ValueError('Invalid workspace path.')
        p.parent.mkdir(parents=True,exist_ok=True)
        if data is None:p.mkdir(exist_ok=True)
        else:
            if not isinstance(data,str):raise ValueError('Invalid file data in backup.')
            raw=base64.b64decode(data,validate=True)
            total+=len(raw)
            if total>max_bytes:raise ValueError('Backup exceeds the 50 MB restore limit.')
            p.write_bytes(raw)
def snapshot_dict():
    return {p.relative_to(store).as_posix():None if p.is_dir() else base64.b64encode(p.read_bytes()).decode() for p in sorted(store.rglob('*'))}
def snapshot():
    return json.dumps(snapshot_dict(),separators=(',',':'))
def entries_sha256(entries):
    return hashlib.sha256(json.dumps(entries,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()
def setup(saved):
    global app
    restore(store,json.loads(saved))
    app=research_studio.ResearchStudio(store)
def restore_workspace(payload):
    global app
    if not isinstance(payload,dict) or payload.get('format') not in ACCEPTED_FORMATS:
        raise ValueError('Choose a Callosum or Callosum-Research workspace backup file.')
    entries=payload.get('entries')
    if not isinstance(entries,dict):raise ValueError('Backup is missing workspace entries.')
    if payload.get('sha256')!=entries_sha256(entries):
        raise ValueError('This backup file looks incomplete or changed, so nothing was replaced.')
    staging=Path('/work_staging')
    prev=Path('/work_prev')
    if staging.exists():shutil.rmtree(staging)
    if prev.exists():shutil.rmtree(prev)
    staging.mkdir(mode=0o700)
    try:
        restore(staging,entries)
        candidate=research_studio.ResearchStudio(staging)
        candidate.state()
    except Exception:
        if staging.exists():shutil.rmtree(staging)
        raise
    try:
        store.rename(prev)
        staging.rename(store)
        app=research_studio.ResearchStudio(store)
        st=app.state()
    except Exception:
        if store.exists():shutil.rmtree(store)
        if prev.exists():prev.rename(store)
        app=research_studio.ResearchStudio(store)
        raise
    finally:
        if prev.exists():shutil.rmtree(prev)
    return st
def request(op,body):
    try:
        if op=='__backup':
            entries=snapshot_dict()
            st=app.state()
            return json.dumps(dict(format='callosum-research-workspace/1',sha256=entries_sha256(entries),
                summary=dict(maps=len(st['brains']),archived=len(st['archived']),saved=len(st['saved']),
                             questions=len(st['questions']),blind_sessions=len(st.get('blind_sessions',[]))),
                entries=entries),allow_nan=False,ensure_ascii=False)
        if op=='__restore':
            return json.dumps(restore_workspace(json.loads(body)),allow_nan=False,ensure_ascii=False)
        value=app.action(op,json.loads(body),None)
        return json.dumps(value,allow_nan=False,ensure_ascii=False)
    except (Exception,SystemExit) as e:
        traceback.print_exc()
        return json.dumps(dict(error=str(e) or type(e).__name__))
