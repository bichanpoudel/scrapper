# Third-party notices

This repository contains no third-party code. `uv` installs these packages from PyPI:

| Package | Licence |
|---|---|
| bottle | MIT |
| Playwright for Python | Apache-2.0 |
| Pillow | MIT-CMU |
| pywebview | BSD-3-Clause |
| pythonnet, clr-loader | MIT |
| PyInstaller (only to build the .exe) | GPL-2.0-or-later, with an exception that allows built apps to have any licence |
| pytest, WebTest (only for tests) | MIT |

The app opens pages with the Brave, Chrome or Edge already on your PC. If none is found it uses the
Chromium that `python -m playwright install chromium` downloads. That browser has its own licences.
