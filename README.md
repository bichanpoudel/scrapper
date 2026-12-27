<p align="center"><img src="docs/images/icon.png" width="96" alt=""></p>
<h1 align="center">Scrapper</h1>
<p align="center">A Windows app that reads the main text of many web pages and saves it as one clean text file.</p>

![A project in Scrapper](docs/images/app.png)

## Features

- **Works on most text pages without setup.** It finds the main text by itself and leaves out menus, footers and link lists. If it picks the wrong part, give it a CSS selector.
- **Number ranges or pasted links.** Use a link such as `https://example.com/book/chapter-{n}` with a first and last number, or paste any list of links.
- **Pages that load late.** A real browser opens each page and waits until the text stops changing.
- **Stop and continue.** Each page is saved as it arrives. Pause, close the app, and resume later. Retry only the pages that failed.
- **Gentle by default.** One page at a time, 5 to 8 seconds between pages, and a longer rest after every 15.
- **A schedule.** Line up projects and they run one after another.

## Install

You need Windows 10 or 11, [uv](https://docs.astral.sh/uv/), and Brave, Chrome or Edge.

```
git clone https://github.com/bichanpoudel/scrapper
cd scrapper
uv run scrapper-app
```

## Build the .exe

Run `build_app.bat`. It makes `Scrapper.exe` in this folder and adds desktop and Start menu shortcuts. The .exe is only the window and uses the `.venv` next to it, so keep it in this folder.

## Tests

```
uv run pytest
```

The tests start a small local website and read it with a real browser. They use no outside site.

## What it will not do

- It does not get past a human check (CAPTCHA), a sign-in page or a paywall. When a site shows a check or refuses the request, the job stops.
- It starts a separate browser with an empty profile. It never uses your own browser profile, cookies or sign-ins.
- It skips pages that the site's `robots.txt` asks programs not to read. You can turn this off for a site you own or have permission to read.

## Responsible use

Being able to read a page does not give you the right to copy or republish it. Check the site's terms and get permission when you need it. Text you save stays under its author's copyright. Keep the pauses long enough that you do not burden the site.

## Privacy

Scrapper has no account, telemetry or update check. It connects only to the pages you list, whatever those pages load, and each site's `robots.txt`. The window talks to a small server on your own PC (`127.0.0.1`) that refuses requests from other websites. Your projects are plain files in the `projects` folder. Set `SCRAPPER_HOME` to keep them somewhere else.

## Licence

[MIT](LICENSE) © 2026 Bichan Poudel. Parts made by others are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
