"""Scrapper: the window. It only shows and controls things; every scrape runs the engine as a separate process."""

from __future__ import annotations

import argparse
import collections
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

if getattr(sys, "frozen", False):               # the .exe is only the window: the engine lives in the .venv beside it
    sys.path.insert(0, str(Path(sys.executable).resolve().parent))

import bottle

from scrapper import core
from scrapper.core import APP_NAME, DEFAULTS, GROUPS, PROJECTS, ROOT, Project

NO_WINDOW = 0x08000000 if os.name == "nt" else 0
WEB_DIR = (Path(getattr(sys, "_MEIPASS", "")) / "scrapper" / "web") if core.FROZEN else Path(__file__).resolve().parent / "web"
ICON_FILE = ROOT / "assets" / "scrapper.ico"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(ROOT))) / "Scrapper"
WINDOW_STATE_FILE = STATE_DIR / "window.json"
INSTANCE_FILE = STATE_DIR / "instance.json"
RESTARTS = 3                                     # a crashed run is started again this many times, then it stops
QUEUE_FILE = core.HOME / "queue.json"                 # the schedule: projects that run one after another

app = bottle.Bottle()


@app.hook("before_request")
def only_this_window() -> None:
    """The server listens on this PC only. This also refuses other web pages in your browser that try to call it."""
    host = bottle.request.get_header("Host", "")
    origin = bottle.request.get_header("Origin")
    if host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost") or (origin and origin != f"http://{host}"):
        raise bottle.HTTPResponse(body='{"error": "forbidden"}', status=403, content_type="application/json")


# ---------------------------------------------------------------- the job runner

def python_exe() -> list[str]:
    if not core.FROZEN:
        return [sys.executable]
    venv = ROOT / ".venv" / "Scripts" / "python.exe"
    return [str(venv)] if venv.is_file() else ["python"]


def kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


class Engine:
    """Starts, watches, pauses and stops the scraper process. One job at a time."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.log: collections.deque[str] = collections.deque(maxlen=3000)
        self.revision = 0
        self.proc: subprocess.Popen | None = None
        self.job = self._idle()
        self.queue: list[str] = [n for n in (core.read_json(QUEUE_FILE, []) or []) if isinstance(n, str) and Project(n).exists()]

    # ---- the schedule
    def _save_queue(self) -> None:
        try:
            core.write_json(QUEUE_FILE, self.queue)
        except OSError:
            pass
        self.revision += 1

    def schedule(self, name: str) -> str:
        """Puts a project in line. Starts it at once when nothing is running. Returns 'started' or 'queued'."""
        with self.lock:
            if self.job["running"] and self.job["project"] == name:
                raise RuntimeError("That project is running now.")
            if name not in self.queue:
                self.queue.append(name)
            self._save_queue()
            busy = self.job["running"]
        if busy:
            return "queued"
        self.start_next()
        return "started"

    def unschedule(self, name: str) -> None:
        with self.lock:
            if name in self.queue:
                self.queue.remove(name)
                self._save_queue()

    def move(self, name: str, step: int) -> None:
        with self.lock:
            if name in self.queue:
                i = self.queue.index(name)
                j = max(0, min(len(self.queue) - 1, i + step))
                self.queue.insert(j, self.queue.pop(i))
                self._save_queue()

    def start_next(self) -> bool:
        """Starts the first scheduled project that still exists."""
        while True:
            with self.lock:
                if self.job["running"] or not self.queue:
                    return False
                name = self.queue.pop(0)
                self._save_queue()
            if not Project(name).exists():
                continue
            try:
                self.start(name)
                self.add_log("Schedule: next up.")
                return True
            except RuntimeError as e:
                self.add_log(f"Schedule: could not start {name}: {e}")

    @staticmethod
    def _idle() -> dict:
        return {"running": False, "state": "idle", "project": "", "total": 0, "done": 0, "failed": 0, "index": 0,
                "current": "", "started": 0, "message": "", "output": ""}

    @property
    def project_name(self) -> str:
        return self.job["project"] if self.job["running"] else ""

    def add_log(self, line: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log.append(f"{stamp}  {line}")
        self.revision += 1

    def start(self, name: str, keys: list[str] | None = None, redo: bool = False) -> None:
        with self.lock:
            if self.job["running"]:
                raise RuntimeError("A job is already running. Wait for it, or stop it first.")
            project = Project(name)
            if not project.exists():
                raise RuntimeError("That project no longer exists.")
            self.job = {**self._idle(), "running": True, "state": "running", "project": name, "started": time.time()}
            self.revision += 1
        threading.Thread(target=self._work, args=(project, keys or [], redo), daemon=True).start()

    def _event(self, e: dict) -> None:
        kind = e.get("ev")
        j = self.job
        if kind == "start":
            j["total"] = e.get("total", 0)
        elif kind == "current":
            j["current"], j["index"] = str(e.get("n", "")), e.get("index", 0)
        elif kind == "chapter":
            if e.get("ok"):
                j["done"] += 1
            else:
                j["failed"] += 1
        elif kind == "log":
            self.add_log(e.get("text", ""))
        elif kind == "done":
            j["output"] = e.get("file", "")
            j["paused"] = bool(e.get("paused"))
        elif kind == "refused":
            j["refused"] = str(e.get("error", ""))
        self.revision += 1

    def _work(self, project: Project, keys: list[str], redo: bool) -> None:
        cmd = [*python_exe(), "-u", "-m", "scrapper.engine", project.name]
        if keys:
            cmd += ["--keys", ",".join(keys)]
        if redo:
            cmd.append("--redo")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)}
        self.add_log(f"Started {project.data().get('title') or project.name}.")
        attempt, code = 0, 1
        try:
            while True:
                attempt += 1
                before = self.job["done"] + self.job["failed"]
                self.proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
                for line in self.proc.stdout:
                    line = line.rstrip()
                    if line.startswith("@@"):
                        try:
                            self._event(json.loads(line[2:]))
                        except ValueError:
                            pass
                    elif line:
                        self.add_log(line)
                code = self.proc.wait()
                if code == 0 or self.job.get("stopping") or attempt > RESTARTS:
                    break
                progressed = self.job["done"] + self.job["failed"] > before
                self.add_log(f"The scraper stopped unexpectedly (code {code}). Starting it again ({attempt}/{RESTARTS})...")
                if not progressed:
                    time.sleep(5)
                self.job.update(total=0, done=0, failed=0)
            if self.job.get("stopping"):
                state, msg = "stopped", "Stopped. Press Resume to carry on from the saved pages."
            elif code != 0:
                state, msg = "failed", "The scraper could not finish. See the Log."
            elif self.job.get("refused"):
                state, msg = "stopped", f"Stopped: {self.job['refused']}."
            elif self.job.get("paused"):
                state, msg = "paused", "Paused. Press Resume to carry on."
            else:
                state, msg = "done", ""
            self.job.update(state=state, message=msg)
            self.add_log(msg or "Finished.")
        except Exception as e:  # noqa: BLE001
            self.job.update(state="failed", message=str(e))
            self.add_log(f"Error: {e}")
        finally:
            self.proc = None
            self.job["running"] = False
            self.revision += 1
        # The schedule carries on after a finished (or failed) project, but not after Pause or Stop.
        if self.job["state"] in ("done", "failed") and self.queue and not shell.closing:
            time.sleep(2)
            self.start_next()

    def _ask(self, word: str) -> None:
        name = self.job["project"]
        if name:
            try:
                Project(name).control.parent.mkdir(parents=True, exist_ok=True)
                Project(name).control.write_text(word, encoding="utf-8")
            except OSError:
                pass

    def pause(self) -> None:
        """Finishes the page in hand, then stops."""
        if self.job["running"]:
            self._ask("pause")
            self.job["message"] = "Pausing after this page..."
            self.revision += 1

    def stop(self) -> None:
        """Ends the job now. Pages already saved are kept."""
        if self.job["running"]:
            self.job["stopping"] = True
            self._ask("stop")
            if self.proc:
                kill_tree(self.proc.pid)


engine = Engine()


# ---------------------------------------------------------------- helpers

def body() -> dict:
    data = bottle.request.json
    return data if isinstance(data, dict) else {}


def fail(status: int, message: str):
    raise bottle.HTTPResponse(body=json.dumps({"error": message}), status=status, content_type="application/json")


@app.error(500)
def on_error(err):
    bottle.response.content_type = "application/json"
    return json.dumps({"error": "Something went wrong inside the app. See the Log for details."})


def require(name: str | None = None) -> Project:
    name = name if name is not None else (bottle.request.query.get("name") or body().get("name") or "")
    p = Project(core.safe_name(name)) if name else None
    if not p or p.name != name or not p.exists():
        fail(404, "That project was not found.")
    return p


def j(data):
    bottle.response.content_type = "application/json"
    return json.dumps(data, ensure_ascii=False)


def ps_quote(path: Path) -> str:
    """A path as a PowerShell string, safe for names with an apostrophe."""
    text = str(path)
    for quote in "'\u2018\u2019\u201a\u201b":                # PowerShell ends a string at any of these
        text = text.replace(quote, quote * 2)
    return f"'{text}'"


def to_recycle_bin(folder: Path) -> bool:
    """Deleting goes to the Recycle Bin, so a click is never final."""
    if os.name != "nt":
        return False
    ps = ("Add-Type -AssemblyName Microsoft.VisualBasic;"
          f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory({ps_quote(folder)},'OnlyErrorDialogs','SendToRecycleBin')")
    try:
        return subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                              creationflags=NO_WINDOW, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def open_path(path: Path, reveal: bool = False) -> None:
    if os.name != "nt":
        return
    if reveal and path.is_file():
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        os.startfile(str(path if path.is_dir() else path.parent))     # noqa: S606


# ---------------------------------------------------------------- pages

@app.get("/")
def index():
    return bottle.static_file("index.html", root=str(WEB_DIR))


@app.get("/style.css")
def css():
    return bottle.static_file("style.css", root=str(WEB_DIR), mimetype="text/css")


@app.get("/app.js")
def js():
    bottle.response.set_header("Cache-Control", "no-store")
    return bottle.static_file("app.js", root=str(WEB_DIR), mimetype="application/javascript")


# ---------------------------------------------------------------- api

@app.get("/api/status")
def api_status():
    job = {k: v for k, v in engine.job.items() if k not in ("stopping", "paused")}
    done = engine.job["done"] + engine.job["failed"]
    eta = None
    if engine.job["running"] and done and engine.job["total"]:
        per = (time.time() - engine.job["started"]) / done
        eta = max(0, round(per * (engine.job["total"] - done)))
    return j({"job": {**job, "eta": eta}, "queue": list(engine.queue), "revision": engine.revision})


@app.get("/api/projects")
def api_projects():
    items = [p.summary() for p in core.list_projects()]
    items.sort(key=lambda s: s["updated"], reverse=True)
    return j({"projects": items})


@app.get("/api/project")
def api_project():
    p = require()
    data = p.data()
    return j({**p.summary(), "source": data.get("source", {}), "chapters": p.chapters(), "settings": p.settings()})


@app.post("/api/create")
def api_create():
    b = body()
    source = {"url": str(b.get("url", "")).strip(), "links": str(b.get("links", "")),
              "start": b.get("start"), "end": b.get("end")}
    try:
        jobs, span = core.make_jobs(source)
    except ValueError as e:
        fail(400, str(e))
    first_url = jobs[0]["url"]
    title = str(b.get("title", "")).strip() or core.guess_title(source["url"] or first_url) or "Untitled"
    name = core.safe_name(title)
    base, n = name, 2
    while Project(name).exists() or (PROJECTS / name).exists():
        name, n = f"{base} {n}", n + 1
    p = Project(name)
    site = first_url.split("/")[2] if first_url.count("/") >= 2 else ""
    p.save({"title": title, "site": site, "created": time.time(), "range": span, "source": source, "chapters": jobs,
            "settings": {k: core.coerce(k, v) for k, v in (b.get("settings") or {}).items() if k in DEFAULTS}})
    return j({"name": name})


@app.post("/api/source")
def api_source():
    """Changes the list of pages. Pages already saved are kept when they are still in the list."""
    p = require()
    b = body()
    source = {"url": str(b.get("url", "")).strip(), "links": str(b.get("links", "")), "start": b.get("start"), "end": b.get("end")}
    try:
        jobs, span = core.make_jobs(source)
    except ValueError as e:
        fail(400, str(e))
    if engine.job["running"] and engine.job["project"] == p.name:
        fail(409, "Stop the job before changing the pages.")
    data = p.data()
    keep = {(j_["key"], j_["url"]) for j_ in jobs}
    for old in data.get("chapters", []):
        if (old["key"], old["url"]) not in keep:          # also when this place in the list is now another link
            for f in (p.text_file(old["key"]), p.fail_file(old["key"])):
                f.unlink(missing_ok=True)
    data.update(source=source, chapters=jobs, range=span)
    if b.get("title"):
        data["title"] = str(b["title"]).strip()
    p.save(data)
    return j({"ok": True})


@app.post("/api/rename")
def api_rename():
    p = require()
    title = str(body().get("title", "")).strip()
    if not title:
        fail(400, "Give the project a name.")
    data = p.data()
    data["title"] = title
    p.save(data)
    return j({"ok": True})


@app.post("/api/delete")
def api_delete():
    p = require()
    if engine.job["running"] and engine.job["project"] == p.name:
        fail(409, "Stop the job before deleting this project.")
    engine.unschedule(p.name)
    if not to_recycle_bin(p.dir):
        shutil.rmtree(p.dir, ignore_errors=True)
        return j({"ok": True, "recycled": False})
    return j({"ok": True, "recycled": True})


@app.get("/api/chapter")
def api_chapter():
    p = require()
    key = bottle.request.query.get("key", "")
    job = next((c for c in p.chapters() if c["key"] == key), None)
    if not job:
        fail(404, "That page was not found.")
    f = p.text_file(key)
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    return j({**job, "text": text, "words": len(text.split())})


@app.post("/api/job/start")
def api_job_start():
    p = require()
    b = body()
    try:
        engine.start(p.name, keys=[str(k) for k in b.get("keys", [])], redo=bool(b.get("redo")))
    except RuntimeError as e:
        fail(409, str(e))
    return j({"ok": True})


@app.post("/api/queue/add")
def api_queue_add():
    p = require()
    try:
        how = engine.schedule(p.name)
    except RuntimeError as e:
        fail(409, str(e))
    return j({"ok": True, "how": how, "position": engine.queue.index(p.name) + 1 if p.name in engine.queue else 0})


@app.post("/api/queue/remove")
def api_queue_remove():
    engine.unschedule(str(body().get("name", "")))
    return j({"ok": True})


@app.post("/api/queue/move")
def api_queue_move():
    b = body()
    engine.move(str(b.get("name", "")), -1 if b.get("up") else 1)
    return j({"ok": True})


@app.post("/api/queue/start")
def api_queue_start():
    if engine.job["running"]:
        fail(409, "A job is already running. The schedule carries on when it finishes.")
    if not engine.start_next():
        fail(400, "Nothing is scheduled.")
    return j({"ok": True})


@app.post("/api/job/pause")
def api_job_pause():
    engine.pause()
    return j({"ok": True})


@app.post("/api/job/stop")
def api_job_stop():
    engine.stop()
    return j({"ok": True})


@app.get("/api/logs")
def api_logs():
    return j({"lines": list(engine.log)})


@app.get("/api/settings")
def api_settings():
    name = bottle.request.query.get("name", "")
    scope = "project" if name else "defaults"
    values = require(name).settings() if name else core.global_defaults()
    return j({"groups": GROUPS, "values": values, "defaults": DEFAULTS, "scope": scope})


@app.post("/api/settings")
def api_settings_save():
    b = body()
    changes = {k: core.coerce(k, v) for k, v in (b.get("changes") or {}).items() if k in DEFAULTS}
    if b.get("scope") == "defaults":
        saved = core.read_json(core.DEFAULTS_FILE, {}) or {}
        saved.update(changes)
        core.write_json(core.DEFAULTS_FILE, saved)
    else:
        p = require(b.get("name", ""))
        data = p.data()
        data.setdefault("settings", {}).update(changes)
        p.save(data)
    return j({"ok": True})


@app.post("/api/settings/reset")
def api_settings_reset():
    b = body()
    keys = [k for k in b.get("keys", []) if k in DEFAULTS]
    if b.get("scope") == "defaults":
        saved = core.read_json(core.DEFAULTS_FILE, {}) or {}
        for k in keys:
            saved.pop(k, None)
        core.write_json(core.DEFAULTS_FILE, saved)
    else:
        p = require(b.get("name", ""))
        data = p.data()
        for k in keys:
            (data.get("settings") or {}).pop(k, None)
        p.save(data)
    return j({"ok": True})


@app.get("/api/storage")
def api_storage():
    rows = []
    for p in core.list_projects():
        s = p.summary()
        chapters = sum(f.stat().st_size for f in p.chapters_dir.glob("*.txt")) if p.chapters_dir.is_dir() else 0
        out = p.combined_file().stat().st_size if p.combined_file().is_file() else 0
        rows.append({"name": p.name, "title": s["title"], "total": p.size(), "chapters": chapters, "output": out,
                     "failed": s["failed"]})
    rows.sort(key=lambda r: r["total"], reverse=True)
    return j({"projects": rows, "root": str(PROJECTS)})


@app.post("/api/storage/clean")
def api_storage_clean():
    """Removes the failed-page notes and the rebuilt combined file; the saved pages stay."""
    p = require()
    freed = 0
    for f in list(p.chapters_dir.glob("*.fail")) + [p.combined_file()] + [p.control]:
        if f.is_file():
            freed += f.stat().st_size
            f.unlink(missing_ok=True)
    return j({"freed": freed})


@app.post("/api/export")
def api_export():
    """Builds the single combined text file from every saved page."""
    p = require()
    path, count = p.build_combined()
    if not path:
        fail(400, "No pages have been saved yet.")
    return j({"path": str(path), "count": count})


@app.get("/api/output")
def api_output():
    p = require()
    f = p.combined_file()
    words = sum(len(p.text_file(c["key"]).read_text(encoding="utf-8").split()) for c in p.jobs() if p.text_file(c["key"]).is_file())
    if not f.is_file():
        return j({"exists": False, "words": words})
    full = bottle.request.query.get("full") == "1"
    text = f.read_text(encoding="utf-8")
    limit = len(text) if full else 6000
    return j({"exists": True, "name": f.name, "path": str(f), "size": f.stat().st_size, "words": words,
              "preview": text[:limit].strip(), "truncated": len(text) > limit})


@app.post("/api/save_copy")
def api_save_copy():
    p = require()
    path, count = p.build_combined()
    if not path:
        fail(400, "No pages have been saved yet.")
    window = shell.window
    if window is None:
        fail(400, "Saving a copy needs the app window.")
    import webview
    target = window.create_file_dialog(webview.SAVE_DIALOG, save_filename=path.name, file_types=("Text file (*.txt)",))
    if not target:
        return j({"saved": False})
    shutil.copyfile(path, target if isinstance(target, str) else target[0])
    return j({"saved": True, "count": count})


@app.post("/api/open")
def api_open():
    b = body()
    what = b.get("what", "root")
    if b.get("url"):
        import webbrowser
        if str(b["url"]).startswith(("http://", "https://")):
            webbrowser.open(str(b["url"]))
        return j({"ok": True})
    if what == "root":
        PROJECTS.mkdir(parents=True, exist_ok=True)
        open_path(PROJECTS)
        return j({"ok": True})
    p = require(b.get("name", ""))
    target = {"output": p.combined_file(), "chapters": p.chapters_dir}.get(what, p.dir)
    if not target.exists():
        target = p.dir
    open_path(target, reveal=bool(b.get("reveal")))
    return j({"ok": True})


@app.get("/api/system")
def api_system():
    chromium = bool(core.find_browser()) or any((Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright").glob("chromium*"))
    return j({"browser": chromium, "python": python_exe()[0], "frozen": core.FROZEN, "root": str(ROOT)})


@app.post("/api/window/close")
def api_window_close():
    how = body().get("how", "stop")
    threading.Thread(target=shell.finish, args=(how,), daemon=True).start()
    return j({"ok": True})


@app.post("/api/window/asked")
def api_window_asked():
    shell.asked.set()
    return j({"ok": True})


# ---------------------------------------------------------------- the window

class ThreadedServer(bottle.ServerAdapter):
    """One thread per request, so a slow call never freezes the window's live updates."""

    def run(self, handler) -> None:
        from socketserver import ThreadingMixIn
        from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

        class Server(ThreadingMixIn, WSGIServer):
            daemon_threads = True

        class Quiet(WSGIRequestHandler):
            def log_message(self, *args) -> None:
                pass

        make_server(self.host, self.port, handler, server_class=Server, handler_class=Quiet).serve_forever()


def find_free_port(start: int = 28510, end: int = 28590) -> int:
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("No free local port found.")


def window_geometry() -> tuple[int, int, int, int]:
    default = (1280, 820, 80, 40)
    if os.name != "nt":
        return default
    try:
        metrics = ctypes.windll.user32.GetSystemMetrics
        sw, sh = metrics(0), metrics(1)
        w, h = min(1500, max(1000, sw - 100)), min(940, max(680, sh - 110))
        return w, h, max(20, (sw - w) // 2), max(20, (sh - h) // 2)
    except Exception:  # noqa: BLE001
        return default


class Shell:
    """What makes the window behave like a Windows app."""

    mutex = None

    def __init__(self) -> None:
        self.window = None
        self.hwnd = 0
        self.closing = False
        self.asked = threading.Event()

    @staticmethod
    def claim() -> bool:
        """True for the first copy. A later copy brings the first one forward instead of opening a window."""
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        Shell.mutex = kernel32.CreateMutexW(None, False, "Local\\ScrapperApp")
        if ctypes.get_last_error() != 183:          # ERROR_ALREADY_EXISTS
            return True
        info = core.read_json(INSTANCE_FILE, {}) or {}
        user32 = ctypes.windll.user32
        hwnd = int(info.get("hwnd", 0))
        if hwnd and user32.IsWindow(hwnd):
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
        return False

    def before_show(self) -> None:
        self.hwnd = int(self.window.native.Handle.ToInt64())
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        INSTANCE_FILE.write_text(json.dumps({"hwnd": self.hwnd, "pid": os.getpid()}), encoding="utf-8")

    def shown(self) -> None:
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        for attribute, value in ((20, 1), (35, 0x1a1614), (36, 0xe1e8ec)):   # dark mode, caption colour, caption text
            data = ctypes.c_int(value)
            dwm(self.hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))   # refused before Windows 11: harmless

    def on_closing(self):
        if self.closing or not engine.job["running"]:
            self.closing = True
            return True
        threading.Thread(target=self._ask, daemon=True).start()
        return False

    def _ask(self) -> None:
        """Asks inside the app. If the page can't answer, Windows asks instead."""
        self.asked.clear()
        threading.Thread(target=lambda: self.window.evaluate_js("window.scrapperAskClose && window.scrapperAskClose()"),
                         daemon=True).start()
        if self.asked.wait(4):
            return
        if ctypes.windll.user32.MessageBoxW(self.hwnd, "Scrapper is not responding. Stop the running job and close?", APP_NAME, 0x34) == 6:
            self.finish("stop")

    def finish(self, how: str) -> None:
        """Ends the job as asked, then closes. Nothing is left running."""
        if how == "pause" and engine.job["running"]:
            engine.pause()
            limit = time.time() + 120
            while engine.job["running"] and time.time() < limit:
                time.sleep(0.25)
        if engine.job["running"]:
            engine.stop()
            limit = time.time() + 15
            while engine.job["running"] and time.time() < limit:
                time.sleep(0.1)
        if not self.closing:
            self.closing = True
            self.window.destroy()

    def keep_title(self) -> None:
        current = None
        while not self.window.events.closed.is_set():
            name = engine.project_name
            title = f"{core.Project(name).data().get('title') or name} - {APP_NAME}" if name else APP_NAME
            if title != current:
                self.window.set_title(title)
                current = title
            time.sleep(0.5)


shell = Shell()


def install_shortcut(exe: Path) -> None:
    """Desktop and Start-menu shortcut for Scrapper.exe."""
    ps = (
        f"$s=(New-Object -ComObject WScript.Shell);"
        f"foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){{"
        f"$l=$s.CreateShortcut((Join-Path $d '{APP_NAME}.lnk'));$l.TargetPath={ps_quote(exe)};"
        f"$l.WorkingDirectory={ps_quote(exe.parent)};$l.IconLocation={ps_quote(Path(str(exe) + ',0'))};$l.Save()}}"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, creationflags=NO_WINDOW)
    print(f"Shortcuts installed for {exe}")


def main() -> None:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--install-shortcut", type=Path, help="Install the Windows desktop and Start-menu shortcut")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--server-only", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.install_shortcut:
        install_shortcut(args.install_shortcut.resolve())
        return
    if not args.server_only and os.name == "nt" and not Shell.claim():
        return
    port = args.port if args.port > 0 else find_free_port()
    url = f"http://127.0.0.1:{port}"
    serve = lambda: bottle.run(app, host="127.0.0.1", port=port, quiet=True, server=ThreadedServer)  # noqa: E731
    if args.server_only:
        serve()
        return
    threading.Thread(target=serve, daemon=True).start()
    time.sleep(0.4)

    import webview
    if os.name == "nt":                         # the taskbar shows Scrapper, not Python
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Scrapper.App")
    w, h, x, y = window_geometry()
    window = webview.create_window(APP_NAME, url=url, width=w, height=h, x=x, y=y, min_size=(900, 620), resizable=True,
                                   background_color="#0d0f12", text_select=True)
    shell.window = window
    window.events.before_show += shell.before_show
    window.events.shown += shell.shown
    window.events.closing += shell.on_closing
    threading.Thread(target=shell.keep_title, daemon=True).start()
    webview.start(icon=str(ICON_FILE) if ICON_FILE.is_file() and not core.FROZEN else None)
    if engine.job["running"]:
        engine.stop()


if __name__ == "__main__":
    main()
