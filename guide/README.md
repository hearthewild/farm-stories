# The Farm Stories user guide

How to use each part of Farm Stories, step by step, with a picture for each step. It is built with
[MkDocs](https://www.mkdocs.org) and [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/) and published
with the website at <https://hearthewild.github.io/farm-stories/guide/> (`.github/workflows/pages.yml`).

- `mkdocs.yml`: the site's settings and its menu (`nav`). A new page goes in `docs/` and in `nav`.
- `docs/`: the pages, in Markdown. A picture is `![What it shows](../img/name.jpg){ .shot }`; a phone picture uses
  `{ .phone }`. Numbered steps go inside `<div class="steps" markdown>` … `</div>`.
- `docs/img/`: the pictures, made by `shots/`. Never put in a picture of a real farm: only the demo farm, and only
  made-up names.

## Languages

The guide is in English, ಕನ್ನಡ, தமிழ் and हिन्दी ([mkdocs-static-i18n](https://ultrabug.github.io/mkdocs-static-i18n/)).
A page's translations sit beside it: `start/simple.md`, `start/simple.kn.md`, `start/simple.ta.md`,
`start/simple.hi.md`, served at `/guide/start/simple/`, `/guide/kn/start/simple/` and so on. A page with no
translation is shown in English. The menu's words are under each language in `mkdocs.yml` (`nav_translations`).

- **The phone's words:** a translated page about the phone uses exactly the app's word for each button
  (`mobile/src/i18n/<lang>.ts`). The computer app is in English, so its buttons stay in English, in bold.
- **When you change an English page,** change its three translations too if you can. Each translation ends with
  `<!-- en: … -->`, a fingerprint of the English it came from; once it is up to date, stamp it:
  `python3 guide/hooks/translations.py stamp kn start/simple.md`. Until then, the built page opens with a note, in
  its own language, that the English has changed, with a link to it. `python3 guide/hooks/translations.py status`
  lists every page and whether each translation is current.
- The pictures are the same in every language (the computer app is English; the Lite pictures show English).
- Kannada, Tamil and Hindi were first written by Claude and want a native speaker's check.

## See it as you write

```bash
python3 -m venv ~/.venvs/guide && ~/.venvs/guide/bin/pip install -r guide/requirements.txt
~/.venvs/guide/bin/mkdocs serve -f guide/mkdocs.yml
```

Then open <http://127.0.0.1:8000>.

## Retake the pictures (before each release)

The pictures come from the real app, running on the demo farm, so they are retaken whenever the screens change.

```bash
cd guide/shots && npm install && npx playwright install chromium-headless-shell
npm run shots                    # every picture
npm run shots -- harvest money   # only those whose names start with these
```

`shoot.mjs` builds the demo farm into a temporary folder, starts the engine on it (port 8833), opens the app's page
(Vite on port 5191, reused if it's already running), and takes each picture in `shots.mjs` at 1280×820, twice the
size, in light colours. The computer is named "Farm office computer" (`FARMSTORIES_COMPUTER_NAME`), so no real
computer's name shows. To add a picture, add an entry to `SHOTS` in `shots.mjs`: its name, what to click first, and
`clip` to take only part of the page.

The phone pictures in `docs/img/phone/` are copied from the website's (`site/images/`).
