# The Farm Stories user guide

How to use each part of Farm Stories, step by step, with a picture for each step. It is built with
[MkDocs](https://www.mkdocs.org) and [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/) and published
with the website at <https://hearthewild.github.io/farm-stories/guide/> (`.github/workflows/pages.yml`).

- `mkdocs.yml`: the site's settings and its menu (`nav`). A new page goes in `docs/` and in `nav`.
- `docs/`: the pages, in Markdown. A picture is `![What it shows](../img/name.jpg){ .shot }`; a phone picture uses
  `{ .phone }`. Numbered steps go inside `<div class="steps" markdown>` … `</div>`.
- `docs/img/`: the pictures, made by `shots/`. Never put in a picture of a real farm: only the demo farm, and only
  made-up names.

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
