"""The scraper process. The window starts this and reads its progress; it never runs inside the window.

    python -m scrapper.engine <project name> [--keys 00001,00002] [--redo]

Every line that starts with @@ on stdout is one JSON event for the window.

Pages are read in a browser this process starts itself with Playwright (scrapper/scrape.py).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import random
import sys
import time

from scrapper import core
from scrapper.scrape import clean


def emit(**event) -> None:
    sys.stdout.write("@@" + json.dumps(event, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def say(text: str) -> None:
    emit(ev="log", text=text)


def keep_awake() -> None:
    if os.name == "nt":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # ES_CONTINUOUS | ES_SYSTEM_REQUIRED


def asked(project: core.Project) -> str:
    try:
        return project.control.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def nap(project: core.Project, seconds: float) -> None:
    """Waits, but wakes at once when the window asks to pause."""
    end = time.time() + seconds
    while time.time() < end and not asked(project):
        time.sleep(0.2)


class Refused(Exception):
    """The site does not want automated reading: the whole job ends, instead of knocking again for every page."""


def run_pages(project: core.Project, cfg: dict, todo: list[dict], get) -> bool:
    """get(job) returns the raw text of one page. Returns True when the run was stopped early."""
    for i, job in enumerate(todo, 1):
        if asked(project):
            return True
        key, label = job["key"], job.get("n") or job["key"]
        emit(ev="current", key=key, n=label, index=i)
        try:
            raw = get(job)
            text = clean(raw, bool(cfg["keep_title"]), cfg["stop_marker"])
            if not text:
                raise RuntimeError("the page had no text after cleaning (check the stop marker in Settings)")
            project.text_file(key).write_text(text, encoding="utf-8")
            try:
                project.fail_file(key).unlink()
            except OSError:
                pass
            emit(ev="chapter", key=key, n=label, ok=True, chars=len(text))
            say(f"Page {label} saved ({len(text):,} characters).")
        except Refused as e:
            project.fail_file(key).write_text(str(e), encoding="utf-8")
            emit(ev="chapter", key=key, n=label, ok=False, error=str(e))
            emit(ev="refused", error=str(e))
            say(f"Page {label}: {e}. Stopping here; the pages already saved are kept.")
            return True
        except Exception as e:  # noqa: BLE001
            project.fail_file(key).write_text(str(e), encoding="utf-8")
            emit(ev="chapter", key=key, n=label, ok=False, error=str(e))
            say(f"Page {label} FAILED: {e}")
        if i < len(todo):
            nap(project, float(cfg["delay"]) + random.uniform(0, float(cfg["jitter"])))
            if i % 15 == 0:
                say("Short rest, to be gentle with the site...")
                nap(project, random.uniform(20, 40))
    return False


def scrape(project: core.Project, cfg: dict, todo: list[dict]) -> bool:
    """Reads the pages in a browser started for this run, with an empty profile: no saved sign-ins or cookies."""
    from playwright.sync_api import sync_playwright

    from scrapper.scrape import Blocked, Robots, fetch_page

    robots = Robots(cfg["user_agent"])
    with sync_playwright() as p:
        say("Starting the browser...")
        browser = p.chromium.launch(headless=bool(cfg["headless"]), executable_path=core.find_browser())
        try:
            options = {"viewport": {"width": 1100, "height": 800}}
            if cfg["user_agent"]:
                options["user_agent"] = cfg["user_agent"]
            page = browser.new_context(**options).new_page()

            def get(job: dict) -> str:
                label = job.get("n") or job["key"]
                if cfg["robots"] and not robots.allowed(job["url"]):
                    raise RuntimeError("the site's robots.txt asks programs not to read this page")
                try:
                    return fetch_page(
                        page, job["url"], cfg["selector"], float(cfg["timeout"]), int(cfg["min_chars"]), int(cfg["retries"]),
                        on_retry=lambda t, why: say(f"Page {label}: {why}. Trying again ({t}/{cfg['retries']})..."))
                except Blocked as e:
                    raise Refused(str(e)) from None

            return run_pages(project, cfg, todo, get)
        finally:
            browser.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--keys", default="", help="only these pages (comma separated keys)")
    ap.add_argument("--redo", action="store_true", help="fetch again even when the page is already saved")
    a = ap.parse_args()

    project = core.Project(a.name)
    if not project.exists():
        say("This project no longer exists.")
        return 2
    cfg = project.settings()
    wanted = {k for k in a.keys.split(",") if k}
    todo = []
    for job in project.jobs():
        if wanted and job["key"] not in wanted:
            continue
        if not a.redo and project.text_file(job["key"]).is_file():
            continue
        todo.append(job)

    project.work_dir.mkdir(parents=True, exist_ok=True)
    project.chapters_dir.mkdir(parents=True, exist_ok=True)
    try:
        project.control.unlink()
    except OSError:
        pass
    keep_awake()
    emit(ev="start", total=len(todo))
    if not todo:
        say("Every page is already saved.")
        path, count = project.build_combined()
        emit(ev="done", paused=False, file=str(path) if path else "", count=count)
        return 0

    stopped = scrape(project, cfg, todo)

    path, count = project.build_combined()
    emit(ev="done", paused=stopped, file=str(path) if path else "", count=count)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
