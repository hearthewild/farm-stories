# Translating the phone app

Simple mode speaks **English, Kannada (ಕನ್ನಡ), Tamil (தமிழ்) and Hindi (हिन्दी)**. The words are in
`mobile/src/i18n/`: `en.ts` is the list every language follows; `kn.ts`, `ta.ts` and `hi.ts` give the same keys in
their language. A key a language leaves out shows in English.

## Checking a language

The Kannada, Tamil and Hindi words were drafted for the first release and **must be read by a native speaker**,
ideally a farmer, before each release. A wrong word on a money screen costs trust. To check one:

1. Open the language's file next to `en.ts`.
2. Read each line as a farmer would hear it. Prefer the everyday word (ಕೂಲಿ, கூலி, मज़दूरी) over a formal one.
3. Keep `{name}`, `{pay}`, `{day}`, `{n}`, `{year}`, `{farm}` and `{where}` as they are: the app fills them in.
4. Send the changes as a pull request, or by email to contact@hearthewild.org.

## Voice words

`mobile/src/simple/parse.ts` lists, per language, the number words (ಆರುನೂರು, அறுநூறு, छह सौ), the words for kinds of
work and money, and words like "sold" and "not paid". Add the words farmers actually say; add a line to
`mobile/tests/parse.test.ts` for each, and run `npm test` in `mobile/`.

## A new language

Add `xx.ts` with the keys of `en.ts`, add it to `LANGS` in `mobile/src/i18n/index.ts` (with its speech code, such as
`te-IN`), and its words to `parse.ts`.
