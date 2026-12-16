# Lite mode: the farm on the phone

(Called Simple until 0.9.7; the code and this file's name still say `simple`.)

Farm Stories began with permaculture farms and a computer at the centre. Lite mode is for the small and medium
farmer (2–10 acres) with only a phone: the farm's **money**, **work and wages**, **harvests and sales**, the **diary**
and **backups**, in **English, Kannada, Tamil and Hindi**, on Android and iPhone, with no internet, no account and
nothing to pay.

## How it works

- **The farm lives on the phone.** The phone keeps the same farm file (a GeoPackage) the computer uses, made from the
  engine's own empty farm (`mobile/src/farm/schema.gen.ts`). It writes the same tables with the same rules: a day's pay
  is the day wage agreed on that day × the days, a work day with a pay is also a Labour line in the money, harvests get
  their lot codes (H2026-001). A computer opens a phone's farm like any other.
- **The farm's place first.** Until it is saved, Today asks "Where is your farm?" (`src/simple/WhereFarm.tsx`): the
  phone's GPS from the farm, or a typed point (as Google Maps copies it too). On a phone alone the place opens the plants
  map; weather, rain and season advice need a computer. Lite mode keeps it in the farm file's `farm_location`, the same key the
  engine uses; Advanced saves it on the computer (`PUT /farm/location`). The computer's Home asks too, until it is typed
  in or the map's middle is confirmed.
- **Lite and Advanced.** One app. Lite shows Today, Money, Work, Harvest and Diary. Advanced shows everything else
  (the map, plants, water, sensors) and needs a computer: on a phone with no computer, Advanced asks you to pair one
  first. Switch in **Settings › Lite or Advanced**, either way, at any time. Nothing is deleted when you switch.
- **Computers come and go.** Pair a computer and the phone's money, work and harvests go to it and the computer's come
  to the phone, at every sync; the newer change of a record wins, and a removal travels too. The phone always keeps
  all of them, so **Settings › Stop using the computer** (or a computer that is gone for good) leaves the phone carrying
  on with everything. Pair another later and it all goes across again. A phone that pairs before it has a farm of its
  own starts one with the computer's farm name and takes all the records.
- **Backups only you can open.** **Back up now** makes one file (`FarmStories-2026-12-14.farmbackup`) and opens the
  phone's share menu: save it to Google Drive, send it to yourself on WhatsApp, or keep it in Files or iCloud Drive.
  It holds the farm, the diary and its photos, sealed with AES-256-GCM under a key made from your passphrase (scrypt).
  The passphrase (five groups of four letters, like `K7QM-2XRT-9PLD-HV3C-W4NB`) is shown once when the farm starts,
  to write on paper; the phone keeps it so later backups need no typing. **Without the passphrase nobody can open a
  backup, us included.** **Open a backup** on any phone brings the farm back.
- **Automatic backups**, on unless turned off in Settings. Once a day (sooner after a change, half an hour after the
  last one) the farm and diary, without photos, are sealed into `Documents/Backups/FarmStories-auto.farmbackup`, and
  the phone's own backup takes it: Android's backup to the owner's Google account includes only that folder
  (`mobile/plugins/withBackupRules.js`; not the settings, where the pairing code is), and iCloud Backup includes the
  app's Documents on an iPhone. Google's limit is 25 MB per app, which is why photos stay out. When the phone's backup
  brings the file back on a new phone, the welcome page offers **Open it**. On Android a folder the farmer picks also
  gets each automatic backup with the photos. Today asks for a backup only when none of this has covered the farm.
- **Voice, free.** Each form has a 🎙️. It uses the phone's own speech recognition (Android's, or the iPhone's Speech
  framework) in your language — on the phone itself when the phone has that language installed. What you say fills
  the form by simple rules, with no AI and no cost: "Ravi six hundred weeding", "ರವಿ 600 ಕಳೆ", "sold 120 kg coffee for
  18000". You always check before saving. The keyboard's own mic works in every field too.
- **PGS-India.** **Settings › PGS-India record** makes a PDF of the year from the farm's records: inputs bought for the
  land (with a ⚠ on any that organic standards don't allow), the work done, harvests and sales, the farmer's pledge,
  and lines for the peer reviewer's and the local group's signatures.

## What stays with the computer

The phone never holds the whole Advanced farm: the map, plants, years of sensor readings, every photo at full size.
Phone-only means the Lite farm and the diary.

## For developers

- `engine/farmstories/phonefarm.py`: the empty farm's SQL (`python -m farmstories phone-schema` writes
  `mobile/src/farm/schema.gen.ts`), the Lite sums, and the both-ways routes `GET /phone/farm?since=` and
  `POST /phone/farm` (workers, work_days, harvest_lots, expenses; newer `updated_at` wins).
- `mobile/src/farm/`: the farm file on the phone (`store.ts`), writes with the engine's rules (`records.ts`), the sums
  (`totals.ts`), both ways (`both.ts`), sealed backups (`sealed.ts`). Plain TypeScript over a small `FarmDb` shape, so
  Node runs it in the tests.
- **The shared cases.** `mobile/tests/fixtures/simple-cases.json` is a small farm's records;
  `simple-expected.json` is what the engine's pages say about them. `engine/tests/test_phonefarm.py` and
  `mobile/tests/farm.test.ts` (`npm test` in `mobile/`) must both give those answers, so the phone's sums can't drift
  from the computer's. When the engine's sums change on purpose: `FARMSTORIES_REGEN=1` on the engine test, then check
  the phone test still passes.
- A schema change that touches these tables needs a phone release too: the phone refuses to write into a newer farm
  file than it knows ("update the app").
- Words: `mobile/src/i18n/` (see [TRANSLATING.md](TRANSLATING.md)). Voice rules: `mobile/src/simple/parse.ts`, tested in
  `mobile/tests/parse.test.ts`.
