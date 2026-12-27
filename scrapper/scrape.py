"""Reading one page: find the main text, wait until it is filled in, and clean it."""

from __future__ import annotations

import re
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from playwright.sync_api import TimeoutError as PWTimeout

# Finds the main text when no selector is given. Every block is scored by the text its own paragraphs hold
# (text directly in it, or in <p>, headings, lists and quotes just below it), less the text that is only links.
FIND_MAIN = r"""
() => {
  const skip = 'nav,header,footer,aside,form,script,style,noscript,[role=navigation],[role=banner],[role=contentinfo],[aria-hidden=true]';
  const inline = new Set(['P','BR','SPAN','A','B','I','EM','STRONG','U','S','SMALL','SUB','SUP','CODE','MARK','FONT',
                          'H1','H2','H3','H4','H5','H6','UL','OL','DL','BLOCKQUOTE','PRE','TABLE','FIGURE','HR']);
  const len = (s) => (s || '').replace(/\s+/g, ' ').trim().length;
  let best = null, top = 0;
  for (const el of document.querySelectorAll('body, article, main, section, div, td, pre')) {
    if (el.closest(skip) || !el.getClientRects().length) continue;
    let own = 0, links = 0;
    for (const n of el.childNodes) {
      if (n.nodeType === 3) own += len(n.textContent);
      else if (n.nodeType === 1 && inline.has(n.tagName) && !n.matches(skip)) {
        own += len(n.innerText);
        if (n.tagName === 'A') links += len(n.innerText);
        else for (const a of n.querySelectorAll('a')) links += len(a.innerText);
      }
    }
    const score = own - 2 * links;
    if (score > top) { top = score; best = el; }
  }
  if (!best) return '';
  // An article split into sections: take the whole <article> or <main> when it holds clearly more text.
  const outer = best.closest('article') || best.closest('main, [role=main]');
  if (outer && outer !== best && !outer.querySelector('nav, form') && len(outer.innerText) > 1.3 * len(best.innerText)) best = outer;
  return best.innerText;
}
"""


def clean(text: str, keep_title: bool, stop_marker: str) -> str:
    if stop_marker:
        cut = text.find(stop_marker)
        if cut != -1:
            text = text[:cut]
    lines = [ln.rstrip() for ln in text.splitlines()]
    if not keep_title:
        for i, ln in enumerate(lines):
            if ln.strip():
                if len(ln) < 160 and re.match(r"^\s*(Chapter|Part|Page)\s+\d+\b", ln, re.I):
                    lines.pop(i)
                break
    return "\n".join(ln for ln in lines if ln.strip()).strip()


class Blocked(Exception):
    """The site refuses automated reading (a human check, a sign-in page or 401/403/429). The job stops; nothing is bypassed."""


def is_challenge(page) -> bool:
    """True when the site shows a 'verify you are human' page instead of its text."""
    try:
        title = page.title().lower()
        if "just a moment" in title or "attention required" in title:
            return True
        body = page.inner_text("body", timeout=3000).lower()
        # A real page can mention these words, so only a short page counts as a check.
        return len(body) < 3000 and any(k in body for k in (
            "verify you are human", "checking your browser", "security verification", "security check required",
            "complete the security check"))
    except Exception:  # noqa: BLE001 - a page that is still changing; treated as "no check"
        return False


class Robots:
    """robots.txt of each site, read once per run."""

    def __init__(self, agent: str = "") -> None:
        self.agent = agent or "Scrapper"
        self.sites: dict[str, RobotFileParser] = {}

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        if site not in self.sites:
            rules = RobotFileParser()
            try:
                with urlopen(Request(site + "/robots.txt", headers={"User-Agent": self.agent}), timeout=15) as r:  # noqa: S310
                    rules.parse(r.read(500_000).decode("utf-8", "replace").splitlines())
            except (OSError, ValueError):       # no robots.txt: nothing is disallowed
                rules.parse([])
            self.sites[site] = rules
        return self.sites[site].can_fetch(self.agent, url)


def read_text(page, selector: str) -> str:
    if not selector:
        return page.evaluate(FIND_MAIN)
    found = page.locator(selector)
    return found.first.inner_text() if found.count() else ""


def fetch_page(page, url: str, selector: str, timeout_s: float, min_chars: int, retries: int, on_retry=None) -> str:
    last = None
    for attempt in range(1, retries + 1):
        try:
            answer = page.goto(url, wait_until="domcontentloaded", timeout=timeout_s * 1000)
            status = answer.status if answer else 200
            page.wait_for_timeout(500)
            if is_challenge(page):
                raise Blocked("the site asks for a human check, so it does not want automated reading")
            if status in (401, 403, 429):
                raise Blocked(f"the site refused the request (HTTP {status})")
            if status in (404, 410):
                raise RuntimeError(f"the page does not exist (HTTP {status})")
            if status >= 400:
                last = f"the site answered with HTTP {status}"
            else:
                previous, end = "", time.time() + timeout_s
                while time.time() < end:                 # the text may be filled in after the page appears
                    text = read_text(page, selector)
                    if len(text) >= max(1, min_chars) and text == previous:
                        return text
                    previous = text
                    page.wait_for_timeout(500)
                last = (f"only {len(previous)} characters of text were found (see 'Shortest real page' in Settings)"
                        if previous else "no text was found on the page")
        except (Blocked, RuntimeError):
            raise
        except PWTimeout:
            last = "the page did not load in time"
        except Exception as e:  # noqa: BLE001 - a dropped connection etc.; reported, then retried
            last = str(e).splitlines()[0][:200]
        if attempt < retries:
            if on_retry:
                on_retry(attempt, last)
            time.sleep(3 * attempt)
    raise RuntimeError(f"failed after {retries} tries: {last}")
