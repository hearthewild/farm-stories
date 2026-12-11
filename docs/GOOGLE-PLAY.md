# Farm Stories on Google Play

The phone app is on GitHub as an APK, and Android warns people before they install an APK from a web page. On Google
Play there is no warning, and updates arrive by themselves. This page is the owner's list for getting there: what is
ready in the repository, what only the owner can do (accounts, payment, identity, the signing key), and the answers to
every form Play Console asks.

Start with a **closed test**. It needs no review of the 12-testers rule and works for any number of farmers who join.

## What is ready in the repository

| What | Where |
|---|---|
| The Play bundle (`.aab`), signed with the project's release key | Each run of the Android workflow keeps it as the artifact `play-bundle-<tag>-<run>` (30 days). It is never added to the GitHub release. |
| Title, short and full description, release note | `mobile/store/play/en-US/` (`title.txt`, `short_description.txt`, `full_description.txt`, `changelogs/<versionCode>.txt`) |
| App icon 512×512, feature graphic 1024×500 | `mobile/store/play/en-US/images/icon.png`, `featureGraphic.png` |
| Six phone screenshots, from the made-up demo farm | `mobile/store/play/en-US/images/phoneScreenshots/` |
| Privacy policy | `docs/PRIVACY.md`, linked as <https://github.com/hearthewild/farm-stories/blob/main/docs/PRIVACY.md> |

The folder layout is the one Fastlane `supply` uses, so the listing can be uploaded by a tool later. For now, paste it
by hand.

## What only the owner does

1. **Make a Google Play developer account** at <https://play.google.com/console/signup>. Choose **Personal** for now (an
   organisation account needs a D-U-N-S number; see "Moving to an organisation later" below). The fee is US$25, once.
   Google checks your identity with a government ID and may ask for a phone and address check. This takes a few days.
2. **Create the app** in Play Console: name "Farm Stories", default language English (United States), **App**, **Free**.
   Tick the declarations.
3. **Choose how the app is signed** (Setup › App signing), before the first upload. See the next section: choose **use
   my own key** so the Play copy and the GitHub APK update each other.
4. **Make a Google Group** for testers (for example one called farm-stories-testers), set so anyone can ask to
   join, or so you add people.
5. **Fill in the forms** below, upload the bundle to **Testing › Closed testing**, add the Google Group as testers, and
   send the review. The first review can take a few days.
6. **Share the opt-in link** Play gives you (Testing › Closed testing › Testers). A farmer opens it, taps "Become a
   tester", then installs from Play like any app.

Claude never makes the account, types a password, pays, or handles the keystore's passwords. The owner does those.

## The signing key: use the project's own

Play signs what it sends to phones with an **app signing key**. Android only lets an app update when the new copy is
signed with the same key as the one installed. So:

- **Use my own key (recommended).** Upload the project's release key (the one in the repository secrets
  `ANDROID_KEYSTORE_B64` and friends) as the app signing key. Then a farmer who installed the GitHub APK can later get
  updates from Play, and the other way round. Play Console shows a command for its tool PEPK; run it on your own
  computer with the keystore file, and it makes an encrypted file to upload. The same key is then also the upload key,
  so the bundles from the workflow upload as they are.
- **Let Google make a key.** Simpler, but Play copies and GitHub APKs can never update each other: a farmer who moves
  from one to the other has to uninstall first, and loses records not yet synced.

Keep the keystore and its passwords backed up somewhere safe, apart from GitHub. If the key is lost, no update can
ever reach phones that have the app.

## Answers for Play Console's forms

### Store listing (Grow › Store presence › Main store listing)

- App name, short description, full description: from `mobile/store/play/en-US/`.
- App icon, feature graphic, phone screenshots: from `mobile/store/play/en-US/images/`.
- App category: **Productivity**. (Tools also fits; Productivity is where farm record apps sit.)
- Contact email: contact@hearthewild.org. Website: <https://hearthewild.github.io/farm-stories/>.

### Privacy policy

<https://github.com/hearthewild/farm-stories/blob/main/docs/PRIVACY.md>

### App access

"All or some functionality is restricted": choose **All functionality is available without special access**. Add this
note for the reviewer:

> No account or sign-in. The app works offline at once: record a moment, plant, harvest or work day, and it is kept on
> the phone. Syncing needs the free Farm Stories desktop app (hearthewild.github.io/farm-stories) on the same Wi-Fi:
> open Settings › Your farm there for the address and pairing code, then Settings › Pair or sync on the phone.

### Ads

**No**, the app has no ads.

### Content rating (IARC questionnaire)

Category **Utility, Productivity, Communication, or Other**. Answer **No** to violence, fear, sexuality, language,
controlled substances, gambling and user-to-user communication. The app does not share the user's location with other
users and has no purchases. Expected rating: Everyone / 3+.

### Target audience

**18 and over**. The app is for people running farms. Choosing only adult ages keeps it out of the Families rules.

### Data safety

Play counts data as "collected" when the app sends it off the phone, even to the farmer's own computer, so declare
it honestly:

| Data type | Collected | Shared | Why | Optional |
|---|---|---|---|---|
| Location › Precise location | Yes | No | App functionality (each record is placed on the farm map) | Yes, a record can be saved without it |
| Photos and videos › Photos, Videos | Yes | No | App functionality (pictures in records and the journal) | Yes |
| Audio › Voice or sound recordings | Yes | No | App functionality (the sound of a video) | Yes |
| App activity › Other user-generated content | Yes | No | App functionality (notes, records, harvests, work days) | No |

- **Is all of the user data collected by your app encrypted in transit?** **No.** On the farm's home Wi-Fi the phone
  talks to the farmer's own computer over plain http. (With a server set up over https, as in `docs/SELF-HOSTING.md`, it
  is encrypted; the form asks about all cases, so answer No.)
- **Do you provide a way for users to request that their data is deleted?** **Yes.** Records live on the farmer's own
  phone and computer, never with Hear The Wild. They are deleted there; uninstalling the app removes the phone's copy.
- Not collected: name, email, contacts, phone number, financial info, health, messages, device IDs, analytics, crash
  logs. The map pictures come from OpenFreeMap, which sees which map area is shown, as any web map does; no farm data is
  sent there.

### Other declarations

- Government app: No. Financial features: None. Health: No. News: No.
- Foreground service, background location, exact alarms: not used (background location is blocked in `app.json`).

## A closed test, and the 12 testers

A **personal** account made after November 2023 must run a closed test with **at least 12 testers opted in for 14 days
in a row** before it can apply for **production** (anyone can find it in Play). Until then:

- The closed test works fully: farmers who join through the opt-in link get the app and its updates from Play, with no
  warnings.
- Fewer than 12 testers is fine for as long as you like. It only means production stays locked.
- Don't use paid "12 testers" services: it breaks Play's rules and can close the account.
- An **organisation** account does not have this rule.

## Moving to an organisation later

No need to publish again. Play's **app transfer** moves the app to another developer account with its listing, its
users, its reviews and its signing key:

1. Make the organisation's Play developer account (it needs a D-U-N-S number, which is free but takes a few weeks).
2. In the old account, Play Console › Settings › Developer account › **App transfers**, and start a transfer to the new
   account's ID. Both accounts need their registration transaction ID (from the $25 payment receipt in Google Payments).
3. The new account accepts. The app keeps its package name `org.hearthewild.farmstories`, so phones keep updating.

The listing's developer name then changes to the organisation. The 12-tester rule does not apply to the organisation
account, so production opens once the app is there.

## Each new version

1. The Android workflow runs on the version tag and keeps `play-bundle-vX.Y.Z-N`. Download it from the run's page.
2. Play Console › Testing › Closed testing › Create new release, upload the `.aab`, paste
   `mobile/store/play/en-US/changelogs/<versionCode>.txt` as the release note, and send it for review.
3. The versionCode must be higher each time. It is set in `app.json`'s `android.versionCode` as
   major·10000 + minor·100 + patch, so 0.9.2 is 902 and 0.9.3 is 903.
