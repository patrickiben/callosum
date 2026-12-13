"""Loopback test fixture for graph comparison endpoints. Never shipped in the HTML."""
import sys

sys.dont_write_bytecode = True

import json
import re
import secrets
import shlex
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import lab
import runs
import status

class InputError(Exception):
    pass


class AppServer(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True
    allow_reuse_address = False


def create_server(token, port=0, studies=None, picker=lambda: None, brains=None, brain_picker=None, opener=lambda path: None, studio=None):
    if not isinstance(token, str) or len(token) < 32:
        raise ValueError("A strong private session token is required.")
    srv = AppServer(("127.0.0.1", port), handler_for(token, studies, picker, brains, brain_picker or (lambda: None), opener))
    srv.studio = studio
    srv.token = token
    return srv


def handler_for(token, studies_file, picker, brains_file, brain_picker, opener):
    pending, pending_brains = {}, {}                       # one-time ids for folders the dialog returned; the page never sends a path
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "Callosum"

        def log_message(self, *_):
            pass

        def guard(self, auth):
            port = self.server.server_port
            here = (f"127.0.0.1:{port}", f"localhost:{port}")         # both name this Mac; any other name is refused
            if self.headers.get("Host") not in here:
                raise PermissionError("This address is not allowed.")
            origin = self.headers.get("Origin")
            if origin is not None and origin not in tuple("http://" + h for h in here):
                raise PermissionError("Open this action from the toolkit's own page.")
            if auth:
                supplied = self.headers.get("X-Toolkit-Token", "")
                if len(supplied) > 200 or not secrets.compare_digest(supplied.encode(), token.encode()):
                    raise PermissionError("This app session ended. Reopen Start Callosum to reconnect.")

        def send(self, content, code=200, ctype="application/json; charset=utf-8", nonce=None):
            if isinstance(content, (dict, list)):
                content = json.dumps(content, ensure_ascii=False).encode()
            elif isinstance(content, str):
                content = content.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            scripts = "'self'" + (f" 'nonce-{nonce}'" if nonce else "")
            # WebKit attaches text-overflow:inherit to native select controls.
            # Permit precisely that declaration. No arbitrary inline styling.
            select_style = "style-src-attr 'unsafe-hashes' 'sha256-3oFxofzq3N//6J8H86e9ul4WT2OkJrtonB66gn/TLJw='; "
            self.send_header("Content-Security-Policy", f"default-src 'none'; script-src {scripts}; style-src 'self'; {select_style}"
                             "connect-src 'self'; img-src 'self' data:; frame-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def body(self, fields):
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json" or self.headers.get("Transfer-Encoding"):
                raise InputError("Use a JSON request from the toolkit page.")
            try:
                n = int(self.headers.get("Content-Length", "-1"))
            except ValueError:
                raise InputError("The request length is invalid.") from None
            if not 0 <= n <= (16_000_000 if fields is None else 16384):
                raise InputError("This request is too large.")
            try:
                data = json.loads(self.rfile.read(n).decode("utf-8"))
            except (ValueError, UnicodeError):
                raise InputError("The request is not valid JSON.") from None
            if fields is None and isinstance(data, dict):return data
            if not isinstance(data, dict) or set(data) != set(fields) or not all(isinstance(v, str) for v in data.values()):
                raise InputError("The request has missing or unknown fields.")
            return data

        def query(self, fields):
            q = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            if set(q) != set(fields) or any(len(v) != 1 for v in q.values()):
                raise InputError("The request has missing or duplicate fields.")
            return {k: v[0] for k, v in q.items()}

        def route(self):
            path = urlsplit(self.path).path
            self.guard(auth=path.startswith("/api/"))
            if self.command == "GET":
                if path == "/api/state":
                    self.send(dict(stages=status.stages(), manual=status.manual_pages(), runner=status.RUNNER, root=str(status.ROOT),
                                   studies=status.read_studies(studies_file)))
                elif path == "/api/studies":
                    self.send([status.study_row(s) for s in status.read_studies(studies_file)])
                elif path == "/api/lab":
                    s = status.find_study(self.query(("study",))["study"], studies_file)
                    self.send(dict(lab.laboratory(s["home"], brains_file), study=s))
                elif path == "/api/lab/blend":
                    q = self.query(("study", "file"))
                    s = status.find_study(q["study"], studies_file)
                    self.send(dict(lab.blend_payload(s["home"], q["file"]), study=s))
                elif path == "/api/blend/preview":
                    q = self.query(("study", "a", "b"))
                    s = status.find_study(q["study"], studies_file)
                    a, b = lab.find_brain(q["a"], brains_file), lab.find_brain(q["b"], brains_file)
                    stamp = runs.new_stamp()
                    self.send(dict(stamp=stamp, result=runs.blend_paths(a["home"], b["home"], stamp)[0],
                                   command=shlex.join(runs.blend_argv(s["home"], a["home"], b["home"], stamp))))
                elif path == "/api/similar/preview":
                    q = self.query(("study", "a", "b"))
                    s = status.find_study(q["study"], studies_file)
                    a, b = lab.find_brain(q["a"], brains_file), lab.find_brain(q["b"], brains_file)
                    stamp = runs.new_stamp()
                    self.send(dict(stamp=stamp, result=runs.similar_paths(a["home"], b["home"], stamp)[0],
                                   command=shlex.join(runs.similar_argv(s["home"], a["home"], b["home"], stamp))))
                elif path == "/api/connect/preview":
                    q = self.query(("study", "a", "b"))
                    s = status.find_study(q["study"], studies_file)
                    a, b = lab.find_brain(q["a"], brains_file), lab.find_brain(q["b"], brains_file)
                    stamp = runs.new_stamp()
                    self.send(dict(stamp=stamp, result=runs.connect_paths(a["home"], b["home"], stamp)[0],
                                   command=shlex.join(runs.connect_argv(s["home"], a["home"], b["home"], stamp))))
                elif path == "/api/traces":
                    s = status.find_study(self.query(("study",))["study"], studies_file)
                    d = status.traces(s["home"])
                    for t in d["traces"]:                # the exact command "Check as the author" runs, shown before it runs
                        t["command"] = shlex.join(runs.check_argv(Path(d["home"]) / t["trace"]))
                    self.send(dict(d, study=s))
                else:
                    self.send({"error": "This page is not part of the app."}, 404)
            elif self.command == "POST":
                if path == "/api/check":
                    d = self.body(("study", "trace"))
                    s = status.find_study(d["study"], studies_file)
                    self.send(runs.check_as_author(s["home"], d["trace"]))
                elif path == "/api/blend":
                    d = self.body(("study", "a", "b", "stamp"))
                    s = status.find_study(d["study"], studies_file)
                    a, b = lab.find_brain(d["a"], brains_file), lab.find_brain(d["b"], brains_file)
                    self.send(runs.blend_vaults(s["home"], a["home"], b["home"], d["stamp"]))
                elif path == "/api/similar":
                    d = self.body(("study", "a", "b", "stamp"))
                    s = status.find_study(d["study"], studies_file)
                    a, b = lab.find_brain(d["a"], brains_file), lab.find_brain(d["b"], brains_file)
                    self.send(runs.similar_vaults(s["home"], a["home"], b["home"], d["stamp"]))
                elif path == "/api/connect":
                    d = self.body(("study", "a", "b", "stamp"))
                    s = status.find_study(d["study"], studies_file)
                    a, b = lab.find_brain(d["a"], brains_file), lab.find_brain(d["b"], brains_file)
                    self.send(runs.connect_vaults(s["home"], a["home"], b["home"], d["stamp"]))
                elif path == "/api/mark-proposed":
                    d = self.body(("study", "file", "n", "mark"))
                    s = status.find_study(d["study"], studies_file)
                    self.send(lab.add_proposed_mark(s["home"], d["file"], d["n"], d["mark"]))
                elif path == "/api/keep":
                    d = self.body(("study", "file", "a", "b", "list", "number", "keep"))
                    s = status.find_study(d["study"], studies_file)
                    self.send(lab.set_kept(s["home"], d["file"], d["a"], d["b"], d["list"], d["number"], d["keep"]))
                elif path == "/api/mark":
                    d = self.body(("study", "file", "n", "mark"))
                    s = status.find_study(d["study"], studies_file)
                    self.send(lab.add_mark(s["home"], d["file"], d["n"], d["mark"]))
                elif path == "/api/mark-glue":
                    d = self.body(("study", "file", "n", "mark"))
                    s = status.find_study(d["study"], studies_file)
                    self.send(lab.add_glue_mark(s["home"], d["file"], d["n"], d["mark"]))
                elif path == "/api/open-note":
                    d = self.body(("study", "file", "n", "side"))
                    s = status.find_study(d["study"], studies_file)
                    opener(lab.note_path(s["home"], d["file"], d["n"], d["side"]))
                    self.send({"opened": True})
                elif path == "/api/brains/choose":
                    self.body(())
                    folder = brain_picker()
                    if folder is None:
                        self.send({"cancelled": True})
                        return
                    pid = secrets.token_hex(16)
                    with lock:
                        pending_brains.clear()
                        pending_brains[pid] = folder
                    self.send({"pending": pid, "home": folder, "name": Path(folder).name.replace("_", " ")})
                elif path == "/api/brains/add":
                    d = self.body(("pending", "name"))
                    with lock:
                        folder = pending_brains.pop(d["pending"], None)
                    if folder is None:
                        raise InputError("Choose the folder again: that choice has expired.")
                    self.send(lab.add_brain(folder, d["name"], brains_file))
                elif path == "/api/studies/choose":
                    self.body(())
                    folder = picker()
                    if folder is None:
                        self.send({"cancelled": True})
                        return
                    pid = secrets.token_hex(16)
                    with lock:
                        pending.clear()
                        pending[pid] = folder
                    self.send({"pending": pid, "home": folder, "name": Path(folder).name})
                elif path == "/api/studies/add":
                    d = self.body(("pending", "name"))
                    with lock:
                        folder = pending.pop(d["pending"], None)
                    if folder is None:
                        raise InputError("Choose the folder again: that choice has expired.")
                    self.send(status.add_study(folder, d["name"], studies_file))
                else:
                    self.send({"error": "This action is not part of the app."}, 404)
            else:
                self.send({"error": "Method not allowed."}, 405)

        def handle_any(self):
            try:
                self.route()
            except PermissionError as e:
                self.send({"error": str(e)}, 403)
            except (InputError, ValueError, LookupError, RuntimeError) as e:
                self.send({"error": str(e)}, 400)
            except subprocess.TimeoutExpired:
                self.send({"error": "The check ran past its time limit and was stopped."}, 500)
            except Exception as e:                       # shown, never hidden
                self.send({"error": f"{type(e).__name__}: {e}"}, 500)

        do_GET = do_POST = handle_any

        def do_PUT(self):
            self.send({"error": "Method not allowed."}, 405)

        do_DELETE = do_PATCH = do_PUT

    return Handler
