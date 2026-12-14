# Simple mode: a farm that lives on the phone

Plan, 14 Dec 2026. **Status: built the same day, all five phases, in 0.9.7** (see `docs/SIMPLE.md`). For the small and medium Indian farmer (2–10 acres) with an Android phone or an iPhone and no
computer. What Farm Stories already does serves permaculture and global farmers; this is the way in for everyone else.

## What the owner decided

- **Who:** the small and medium Indian farmer: daily-wage workers, mandi or trader sales, accounts in a notebook.
- **Where the farm lives:** on the phone, offline, with no account. Hear The Wild runs no server for farms ("not yet").
- **Backups matter:** encrypted, so only the farmer can open them, kept where the farmer chooses (Google Drive first).
- **Forms first.** Voice uses the phone's own speech-to-text. The assistant must never cost the farmer money.
- **One app** with a Simple mode and an Advanced mode. **Advanced needs a paired computer**: a phone on its own is
  Simple only, and pairing a computer is what turns Advanced on.
- **Languages, in order:** English, Kannada, Tamil, Hindi.
- **Android and iPhone** both, from the start.
- **Computers come and go:** a farmer can run a desktop alongside the phone, stop using it later, and the phone carries
  on; computers can be added and removed; Simple and Advanced can be switched both ways at any time.

## How it works

### One farm file, wherever it lives

The phone keeps the farm in **the same farm file the computer uses** (a GeoPackage, which is SQLite), made from a
template the engine builds (`newfarm`), shipped inside the app. The phone writes the same tables with the same columns
(`expenses`, `work_days`, `harvest_lots`, `people`, `journal`, `farm_meta`), so:
- the change log and undo work the same way, because they are SQLite triggers inside the file;
- moving the farm between the phone and a computer is copying one file, which Farm Stories already does between a
  computer and a server (`homecopy.py`: pieces, hashes, "make this the farm's home");
- a computer opening a phone's farm upgrades it as it does any older farm file (`schema.migrate`).

The phone only ever writes the Simple tables. The map, plants, water, sensors, solar and reports stay the computer's.

**Schema versions:** the phone knows which `schema_version` it writes. It refuses to write into a newer file than it
knows (it says "update the app"), and the computer upgrades older files as now.

### Where the home is

| Situation | Home | The phone |
|---|---|---|
| Phone only | the phone | holds the whole Simple farm |
| Phone and a computer | the farmer chooses: phone or computer | always keeps a full copy of the Simple records, pulled at each sync, and writes offline as now |
| Computer stopped on purpose | "Give the farm back to this phone" on the computer | becomes the home again |
| Computer lost or broken | after N days without the home, the phone offers "Carry on from this phone" | takes over from its own copy; the Advanced parts come back from the backup when a new computer is added |

Two homes must never write at once: the same rule and the same "home number" as the computer/server move today.

### Totals on the phone

Money, wages owed and harvest profit are worked out today by the engine in Python (`expenses.lines`,
`farmwork.labour`, `farmwork.wages`, `farmwork.harvests`, `farmwork.profit`). The phone gets its own TypeScript versions
of only these. To keep them honest, a shared test: the engine writes its answers for the demo farm (and a few
hand-made cases: rupees and paise, half days, advances, a settled week) to JSON fixtures, and the phone's tests must
give the same answers from the same file.

### Simple and Advanced

- **Simple** (the default on a new phone): Today, Money, Work and wages, Harvest and sales, Diary, Backup, Settings.
- **Advanced:** everything the app has now. On a phone with no computer paired, the switch says "Pair a computer to
  use Advanced" and leads to pairing.
- Switching hides or shows pages; nothing is deleted. The desktop gets the same switch (a desktop is Advanced by
  default).

### Voice, free

A 🎙️ on each form uses the phone's own speech-to-text (Android's speech recognizer, iOS's Speech framework, through
one Expo module), on the device where the language pack allows. What is heard fills the form's fields by simple rules,
not a paid AI: names from the farm's people, numbers ("six hundred", "ಆರು ನೂರು"), the farm's own work kinds and
crops. The farmer always checks before saving. To check on real phones: which of Kannada, Tamil and Hindi each
platform hears on the device, and which need the internet.

### Backups

- **Phase 1:** "Back up now" makes one encrypted file (AES-GCM, a key made from the farmer's passphrase) and opens the
  phone's share sheet: Google Drive, WhatsApp to yourself, Files, iCloud Drive. A weekly reminder. "Restore from a
  backup" opens a file. The passphrase is shown once as words to write down; without it, the backup can't be opened by
  anyone, us included.
- **Later:** automatic upload to the farmer's own Google Drive (its app-data folder), which needs Google's app review.

## Phases

1. **The farm on the phone (Android and iPhone, English).**
   - The farm template in the app; Simple records written into it; Today, Money, Work and wages, Harvest and sales,
     Diary.
   - Totals on the phone, with the shared tests against the engine.
   - Encrypted backup and restore through the share sheet; the weekly reminder.
   - Simple mode by default; Advanced asks for a computer.
   - Done when: a new phone with no computer records a month of money, wages and harvests, shows the same totals the
     engine gives for the same file, backs up, is wiped, and restores.
2. **Computers come and go.**
   - The phone keeps a full copy while a computer is the home; "Give the farm back to this phone"; "Carry on from this
     phone"; pairing a computer to a phone-home farm (the computer takes a copy, or becomes the home).
   - Done when: phone only → add a Mac → Mac is home → Mac switched off for good → phone carries on, nothing lost, and
     the same with a planned hand-back.
3. **Kannada, Tamil, Hindi.**
   - Every Simple screen in all four; Indian number style (₹1,25,000); dates in the farmer's language.
   - The words checked by a native speaker of each before release (a wrong word on a money screen costs trust).
4. **Voice on the forms.** The 🎙️ on each form, the rules that fill fields, tested in all four languages on real
   Android and iPhones.
5. **PGS-India and the website.** A PGS-India record from the phone as a PDF to share; the website and the Play Store
   and App Store pages led by money, wages and PGS, with the rest under "Advanced".

## Risks and open questions

- **Two sets of totals** (Python and TypeScript) can drift: the shared fixtures are the guard, run in both test suites.
- **Engine schema changes** must keep the Simple tables readable by the phone; a schema change touching them needs a
  phone release too. Noted in the RUNBOOK's release checklist.
- **Lost passphrase = lost backup.** Said plainly when it is made.
- **Speech in Kannada and Tamil on iPhone** is uncertain until tried.
- **A first farmer to try it:** two weeks with one or two real farmers (or the farm's own workers) before it goes to
  the groups.
