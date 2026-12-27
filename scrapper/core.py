"""Projects on disk: what a scrape job is, where its files live, and the settings it uses."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

APP_NAME = "Scrapper"
FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("SCRAPPER_HOME") or ROOT)       # where projects and settings are kept
PROJECTS = HOME / "projects"
DEFAULTS_FILE = HOME / "defaults.json"


def find_browser() -> str | None:
    """Path of Brave (preferred) or Chrome/Edge, so the scraper uses the browser you actually have."""
    pf, pf86, local = (os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"))
    for base, rel in [(pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"), (pf86, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
                      (local, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
                      (pf, r"Google\Chrome\Application\chrome.exe"), (pf86, r"Google\Chrome\Application\chrome.exe"),
                      (local, r"Google\Chrome\Application\chrome.exe"), (pf86, r"Microsoft\Edge\Application\msedge.exe")]:
        if base and (Path(base) / rel).is_file():
            return str(Path(base) / rel)
    return None


DEFAULTS = {
    "delay": 5,
    "jitter": 3,
    "retries": 3,
    "timeout": 45,
    "selector": "",
    "stop_marker": "",
    "keep_title": True,
    "min_chars": 200,
    "separator": "===== {n} =====",
    "robots": True,
    "user_agent": "",
    "headless": True,
}

# What the Settings screen shows. type: number | text | bool
GROUPS = [
    {"id": "pace", "title": "Pace", "intro": "How gently the pages are fetched. A longer wait is kinder to the site and fails less.", "fields": [
        {"key": "delay", "label": "Wait between pages", "type": "number", "min": 1, "max": 120, "step": 0.5, "unit": "seconds",
         "help": "The base pause after each page."},
        {"key": "jitter", "label": "Random extra wait", "type": "number", "min": 0, "max": 30, "step": 0.5, "unit": "seconds",
         "help": "A random amount up to this is added to each pause."},
        {"key": "retries", "label": "Tries per page", "type": "number", "min": 1, "max": 10, "step": 1,
         "help": "A page that fails is tried again this many times before it is marked failed."},
        {"key": "timeout", "label": "Page timeout", "type": "number", "min": 10, "max": 180, "step": 5, "unit": "seconds",
         "help": "How long to wait for a page and its text to load."},
    ]},
    {"id": "page", "title": "Reading the page", "intro": "Where the text sits on the page, and what to cut out of it.", "fields": [
        {"key": "selector", "label": "Text selector", "type": "text",
         "help": "Leave empty to find the main text automatically. If that picks the wrong part, enter a CSS selector "
                 "for the element that holds the text, such as article or .post-content."},
        {"key": "stop_marker", "label": "Stop at this text", "type": "text",
         "help": "The text is cut off where this appears (a footer or \"read next\" line). Leave empty to keep everything."},
        {"key": "keep_title", "label": "Keep the “Chapter N: Title” line", "type": "bool",
         "help": "Off removes the first line when it is a Chapter, Part or Page heading."},
        {"key": "min_chars", "label": "Shortest real page", "type": "number", "min": 0, "max": 5000, "step": 50, "unit": "characters",
         "help": "Shorter text is treated as not loaded yet and waited for."},
    ]},
    {"id": "out", "title": "Output", "intro": "How the finished file is laid out.", "fields": [
        {"key": "separator", "label": "Line between pages", "type": "text",
         "help": "Use {n} for the page number."},
    ]},
    {"id": "browser", "title": "Browser", "intro": "How the scraper presents itself to the site.", "fields": [
        {"key": "robots", "label": "Follow robots.txt", "type": "bool",
         "help": "Skips pages the site asks programs not to read. Turn this off only for a site you own or have permission to read."},
        {"key": "user_agent", "label": "User agent", "type": "text",
         "help": "The name sent to the site. Leave empty for the browser's own. A name with a contact address is good manners."},
        {"key": "headless", "label": "Hide the browser window", "type": "bool",
         "help": "Turn off to watch it work."},
    ]},
]


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def global_defaults() -> dict:
    return {**DEFAULTS, **(read_json(DEFAULTS_FILE, {}) or {})}


def coerce(key: str, value):
    """Settings arrive from the page as anything; this makes them the type the engine expects."""
    base = DEFAULTS[key]
    if isinstance(base, bool):
        return bool(value)
    if isinstance(base, (int, float)):
        try:
            v = float(value)
        except (TypeError, ValueError):
            return base
        return int(v) if isinstance(base, int) else v
    return str(value if value is not None else "")


def safe_name(text: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text or "").strip(" .")
    name = re.sub(r"\s+", " ", name)[:60].strip(" .")
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name, re.I):       # names Windows keeps for devices
        name = "_" + name
    return name or "Untitled"


def guess_title(url: str) -> str:
    """'https://example.com/en/book/49105/some-title-here' -> 'Some title here'."""
    parts = [p for p in re.sub(r"https?://", "", url.strip()).split("?")[0].split("/")[1:] if p and "{n}" not in p]
    parts = [p for p in parts if not re.fullmatch(r"(chapter|page|part)?-?\d+", p)]
    slug = next((p for p in reversed(parts) if not re.fullmatch(r"[a-z]{2}", p) and "." not in p), "")
    text = re.sub(r"[-_]+", " ", slug).strip()
    return (text[:1].upper() + text[1:]) if text else ""


def page_number(url: str) -> str:
    """The number at the end of a link: '.../chapter-12' or '...?page=12' -> '12'."""
    m = re.search(r"(?<!\d)(\d{1,6})(?:\.html?)?/?$", url)
    return m.group(1) if m else ""


class Project:
    def __init__(self, name: str) -> None:
        self.name = name
        self.dir = PROJECTS / name
        self.file = self.dir / "project.json"
        self.chapters_dir = self.dir / "chapters"
        self.output_dir = self.dir / "output"
        self.work_dir = self.dir / "work"
        self.control = self.work_dir / "control"

    # ---- data
    def exists(self) -> bool:
        return self.file.is_file()

    def data(self) -> dict:
        return read_json(self.file, {}) or {}

    def save(self, data: dict) -> None:
        write_json(self.file, data)

    def settings(self) -> dict:
        saved = self.data().get("settings") or {}
        return {**global_defaults(), **{k: v for k, v in saved.items() if k in DEFAULTS}}

    def jobs(self) -> list[dict]:
        return self.data().get("chapters") or []

    # ---- chapter files
    def text_file(self, key: str) -> Path:
        return self.chapters_dir / f"{key}.txt"

    def fail_file(self, key: str) -> Path:
        return self.chapters_dir / f"{key}.fail"

    def chapter_state(self, job: dict) -> dict:
        f = self.text_file(job["key"])
        if f.is_file():
            return {"status": "done", "chars": f.stat().st_size}
        ff = self.fail_file(job["key"])
        if ff.is_file():
            try:
                err = ff.read_text(encoding="utf-8").strip()
            except OSError:
                err = ""
            return {"status": "failed", "error": err}
        return {"status": "pending"}

    def chapters(self) -> list[dict]:
        return [{**j, **self.chapter_state(j)} for j in self.jobs()]

    def combined_file(self) -> Path:
        return self.output_dir / f"{self.name}.txt"

    def build_combined(self) -> tuple[Path | None, int]:
        """All saved pages, in order, in one file. Returns the file and how many pages are in it."""
        sep = self.settings()["separator"]
        parts, count = [], 0
        for j in self.jobs():
            f = self.text_file(j["key"])
            head = sep.replace("{n}", str(j.get("n") or j["key"]))
            if f.is_file():
                parts.append(f"\n{head}\n\n{f.read_text(encoding='utf-8').strip()}\n")
                count += 1
            elif self.fail_file(j["key"]).is_file():
                parts.append(f"\n{head} (FAILED)\n\n")
        if not count:
            return None, 0
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.combined_file().write_text("".join(parts), encoding="utf-8")
        return self.combined_file(), count

    def size(self) -> int:
        total = 0
        for root, _dirs, files in os.walk(self.dir):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        return total

    def summary(self) -> dict:
        data = self.data()
        chapters = self.chapters()
        stamps = [self.file.stat().st_mtime] if self.file.exists() else [0]
        if self.chapters_dir.is_dir():
            for f in self.chapters_dir.iterdir():
                try:
                    stamps.append(f.stat().st_mtime)
                except OSError:
                    pass
        return {
            "name": self.name,
            "title": data.get("title") or self.name,
            "site": data.get("site", ""),
            "total": len(chapters),
            "done": sum(1 for c in chapters if c["status"] == "done"),
            "failed": sum(1 for c in chapters if c["status"] == "failed"),
            "chars": sum(c.get("chars", 0) for c in chapters),
            "range": data.get("range", ""),
            "created": data.get("created", 0),
            "updated": max(stamps),
            "has_output": self.combined_file().is_file(),
        }


def list_projects() -> list[Project]:
    PROJECTS.mkdir(parents=True, exist_ok=True)
    return [Project(p.name) for p in PROJECTS.iterdir() if (p / "project.json").is_file()]


def make_jobs(source: dict) -> tuple[list[dict], str]:
    """Turns 'a link with {n}, from page, to page' or a pasted list of links into the job list."""
    links = [l.strip() for l in (source.get("links") or "").splitlines() if re.match(r"https?://[^/\s]+", l.strip())]
    if links:
        numbers = [page_number(u) for u in links]
        if len(set(numbers)) != len(numbers):               # not a numbered series: count them instead
            numbers = [""] * len(links)
        jobs = [{"key": f"{i:05d}", "n": n or str(i), "url": u} for i, (u, n) in enumerate(zip(links, numbers), 1)]
        return jobs, f"{len(jobs)} link{'' if len(jobs) == 1 else 's'}"
    pattern = (source.get("url") or "").strip()
    if not re.match(r"https?://[^/\s]+", pattern):
        raise ValueError("Enter the link of a page, or paste a list of links.")
    if "{n}" not in pattern:                                # 'https://site/book/chapter-1' -> 'https://site/book/chapter-{n}'
        number = page_number(pattern)
        if not number:
            raise ValueError("Put {n} in the link where the page number goes, for example https://example.com/book/chapter-{n}")
        at = pattern.rindex(number)
        pattern = pattern[:at] + "{n}" + pattern[at + len(number):]
    try:
        a, b = int(source.get("start")), int(source.get("end"))
    except (TypeError, ValueError):
        raise ValueError("Page numbers must be whole numbers.") from None
    if a < 0 or b < a:
        raise ValueError("The last page must not be before the first.")
    if b - a >= 5000:
        raise ValueError("That is more than 5000 pages at once. Split it into smaller projects.")
    jobs = [{"key": f"{n:05d}", "n": str(n), "url": pattern.replace("{n}", str(n))} for n in range(a, b + 1)]
    return jobs, f"{a}–{b}"
