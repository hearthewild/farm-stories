"""Keeps the guide's translations honest.

Each translated page (start/simple.kn.md next to start/simple.md) ends with a stamp, `<!-- en: 1a2b3c4d5e6f -->`: the
first 12 hex of the SHA-256 of the English page it was translated from. When the English page changes and the
translation doesn't, the built page opens with a note in its own language that it may be behind, with a link to the
English. A page with no translation is shown in English by the i18n plugin.

As a script:
    python3 guide/hooks/translations.py status          every translation and whether it is current
    python3 guide/hooks/translations.py stamp kn PAGE   mark PAGE's Kannada as translated from today's English
    python3 guide/hooks/translations.py stamp all       stamp every translation (only right after translating all)
"""
import hashlib
import os
import re
import sys

LANGS = ('kn', 'ta', 'hi')
STAMP = re.compile(r'\n*<!-- en: ([0-9a-f]{12}) -->\s*$')
DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs')
NOTE = {
    'kn': ('ಈ ಪುಟ English ನಲ್ಲಿ ಬದಲಾಗಿದೆ', 'ಅನುವಾದ ಹಿಂದೆ ಇರಬಹುದು. ಹೊಸದನ್ನು English ನಲ್ಲಿ ಓದಿ'),
    'ta': ('இந்தப் பக்கம் English-இல் மாறியுள்ளது', 'மொழிபெயர்ப்பு பின்தங்கியிருக்கலாம். புதியதை English-இல் படியுங்கள்'),
    'hi': ('यह पेज English में बदल गया है', 'हो सकता है अनुवाद पुराना हो। नया English में पढ़ें'),
}


def english_hash(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def split(src):
    """'start/simple.kn.md' -> ('start/simple.md', 'kn'); an English page -> (src, None)."""
    m = re.match(r'^(.*)\.(%s)\.md$' % '|'.join(LANGS), src)
    return (m.group(1) + '.md', m.group(2)) if m else (src, None)


def stale(src, text):
    """For a translated page: None if current, else the English page's path. English pages are never stale."""
    en, lang = split(src)
    if not lang:
        return None
    m = STAMP.search(text)
    p = os.path.join(DOCS, en)
    return en if os.path.exists(p) and (not m or m.group(1) != english_hash(p)) else None


# MkDocs hook (mkdocs.yml: hooks: [hooks/translations.py])
def on_page_markdown(markdown, page, config, files, **kw):
    src = page.file.src_uri
    en = stale(src, markdown)
    body = STAMP.sub('\n', markdown)
    if not en:
        return body
    title, text = NOTE[split(src)[1]]
    path = en[:-3]
    path = path[:-5] if path == 'index' or path.endswith('/index') else path + '/'
    url = config['site_url'].rstrip('/') + '/' + path
    return f'!!! warning "{title}"\n    {text}: [English]({url})\n\n' + body


def main(argv):
    pages = sorted(os.path.relpath(os.path.join(d, f), DOCS) for d, _, fs in os.walk(DOCS) for f in fs
                   if f.endswith('.md') and not split(f)[1])
    if argv[:1] == ['status']:
        for en in pages:
            row = []
            for lang in LANGS:
                tp = os.path.join(DOCS, en[:-3] + f'.{lang}.md')
                row.append(f'{lang}:' + ('-' if not os.path.exists(tp) else
                                         'behind' if stale(en[:-3] + f'.{lang}.md', open(tp, encoding='utf-8').read()) else 'ok'))
            print(f'{en:28} ' + '  '.join(row))
        return 0
    if argv[:1] == ['stamp'] and len(argv) >= 2:
        langs = LANGS if argv[1] == 'all' else (argv[1],)
        todo = pages if argv[1] == 'all' or len(argv) == 2 else [argv[2]]
        for en in todo:
            for lang in langs:
                tp = os.path.join(DOCS, en[:-3] + f'.{lang}.md')
                if not os.path.exists(tp):
                    continue
                text = STAMP.sub('', open(tp, encoding='utf-8').read()).rstrip('\n')
                with open(tp, 'w', encoding='utf-8') as f:
                    f.write(f'{text}\n\n<!-- en: {english_hash(os.path.join(DOCS, en))} -->\n')
        return 0
    print(__doc__)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
