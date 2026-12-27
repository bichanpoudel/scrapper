"""Real pages from a small local server, read by a real browser."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scrapper import core

pytestmark = pytest.mark.skipif(not core.find_browser(), reason="no Brave, Chrome or Edge on this PC")

NAV = "<nav>" + "".join(f"<a href='/{i}'>Menu link number {i}</a> " for i in range(60)) + "</nav>"
LINE = "The lighthouse keeper wrote down the weather every morning and every night. "
ARTICLE = f"<title>One</title>{NAV}<article><h1>Page {{n}} title</h1>" + f"<p>{LINE}</p>" * 8 + "</article><footer>Footer words</footer>"
FORUM = f"<title>Two</title><table><tr><td>{NAV}</td><td><div id=x>Second layout {{n}}<br>" + f"{LINE}<br>" * 8 + "</div></td></tr></table>"
LATE = "<title>Three</title><div id=app>Loading</div><script>setTimeout(()=>{app.innerHTML='<h2>Late text {n}</h2><p>" + LINE * 8 + "</p>'},1200)</script>"
CHECK = "<title>Just a moment...</title><p>Verify you are human</p>"


@pytest.fixture(scope="module")
def site():
    hits = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            kind, _, n = self.path.strip("/").partition("/")
            page = {"article": ARTICLE, "forum": FORUM, "late": LATE, "check": CHECK, "private": ARTICLE}.get(kind)
            if self.path == "/robots.txt":
                page = "User-agent: *\nDisallow: /private/\n"
            data = (page or "missing").replace("{n}", n).encode()
            self.send_response(200 if page else 404)
            self.send_header("Content-Type", "text/plain" if self.path == "/robots.txt" else "text/html")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", hits
    server.shutdown()


def run(tmp_path, url, end=2):
    folder = tmp_path / "projects" / "Test"
    jobs, _ = core.make_jobs({"url": url, "start": 1, "end": end})
    core.write_json(folder / "project.json", {"title": "Test", "chapters": jobs, "settings": {"delay": 0, "jitter": 0, "timeout": 10, "retries": 1}})
    out = subprocess.run([sys.executable, "-m", "scrapper.engine", "Test"], capture_output=True, text=True, encoding="utf-8",
                         env={**os.environ, "SCRAPPER_HOME": str(tmp_path), "PYTHONIOENCODING": "utf-8"}, timeout=120)
    assert out.returncode == 0, out.stderr
    events = [json.loads(line[2:]) for line in out.stdout.splitlines() if line.startswith("@@")]
    result = folder / "output" / "Test.txt"
    return events, result.read_text(encoding="utf-8") if result.exists() else ""


@pytest.mark.parametrize("kind,first", [("article", "Page {} title"), ("forum", "Second layout {}"), ("late", "Late text {}")])
def test_layouts(tmp_path, site, kind, first):
    _, text = run(tmp_path, f"{site[0]}/{kind}/{{n}}")
    assert first.format(1) in text and first.format(2) in text
    assert text.count("lighthouse") == 16
    assert "Menu link" not in text and "Footer" not in text


def test_human_check_stops_the_job(tmp_path, site):
    events, _ = run(tmp_path, f"{site[0]}/check/{{n}}", end=3)
    assert any(e["ev"] == "refused" for e in events)
    assert "/check/2" not in site[1]


def test_robots_txt(tmp_path, site):
    events, text = run(tmp_path, f"{site[0]}/private/{{n}}")
    assert not text and "/private/1" not in site[1]
    assert "robots.txt" in next(e["error"] for e in events if e["ev"] == "chapter")
