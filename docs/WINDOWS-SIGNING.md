# Signing Farm Stories for Windows

Without a signature, Windows warns people who download Farm Stories ("Windows protected your PC", "Unknown
publisher"). Two free ways take that away:

1. **The Microsoft Store.** It installs with no warning, and updates itself. The Store signs the app.
2. **SignPath Foundation** signs the installers downloaded from the website and GitHub. They then show a real
   publisher ("SignPath Foundation") instead of "Unknown publisher".

   For the first weeks of a new signature, SmartScreen can still warn now and then, until enough people have installed
   it. No certificate skips this any more, the costly "EV" kind included.

Everything in the repository is ready: the Store package (`scripts/build_msix.py`), the signing step
([windows.yml](../.github/workflows/windows.yml)), the [code signing policy](../CODE_SIGNING_POLICY.md) and the
[privacy policy](PRIVACY.md). What's left needs the owner, because it makes accounts in the owner's name.

## 1. The Microsoft Store

**Set up (11 Dec 2026):** reserved as *Farm Stories* by *Hear The Wild*, type **MSIX or PWA app**. Store ID
`9MWPJ9M0JM8R` (<https://apps.microsoft.com/detail/9MWPJ9M0JM8R>, live since 14 Dec 2026: 0.9.7, the second try). Package identity
`HearTheWild.FarmStories`, publisher `CN=B6997C47-DA1A-4C5A-885D-D1D8BDC37D6F`, display name *Hear The Wild*; family
name `HearTheWild.FarmStories_1h17v983frtwy`. The three identity values are set as the public repo's variables
`MSIX_NAME`, `MSIX_PUBLISHER`, `MSIX_PUBLISHER_NAME`. Don't choose "EXE or MSI app": that type needs an installer
already signed, and links to it instead of taking a file.

1. **Make a developer account.**
   - Go to [storedeveloper.microsoft.com](https://storedeveloper.microsoft.com) and choose **Individual**. It's free.
   - Sign in with a Microsoft account, and verify your identity with an ID document and a selfie, as it asks.
2. **Reserve the name.** In [Partner Center](https://partner.microsoft.com/dashboard/apps-and-games/overview), go to
   **Apps and games › New product › MSIX or PWA app**, and reserve **Farm Stories**.
3. **Copy the app's identity.**
   - Open **Product management › Product identity**. It shows three values: `Package/Identity/Name`,
     `Package/Identity/Publisher` and `Package/Properties/PublisherDisplayName`.
   - In GitHub, open **hearthewild/farm-stories › Settings › Secrets and variables › Actions › Variables**. Add them
     as `MSIX_NAME`, `MSIX_PUBLISHER` and `MSIX_PUBLISHER_NAME`.
   - None of them is secret: they appear in every Store package. Claude can set them with `gh variable set` once you
     paste them.
4. **Get the package.**
   - Run the Windows build: **Actions › Windows installer › Run workflow**, or push the next version tag.
   - Download the **store-msix-…** artifact. Inside is `Farm-Stories-windows-store.msix`.
5. **Make the submission** in Partner Center:
   - **Pricing and availability:** free, all markets.
   - **Properties:** category *Productivity*, or *Business*.
     - Privacy policy URL: `https://github.com/hearthewild/farm-stories/blob/main/docs/PRIVACY.md`
     - Website: `https://hearthewild.github.io/farm-stories/`
     - Support contact: contact@hearthewild.org
   - **Age ratings:** answer the questionnaire. The app has no chat between people, no purchases, and no ads.
   - **Packages:** upload the `.msix`.
   - **Store listings:** description, screenshots (at least one, 1366×768 or larger) and search terms. Claude can
     draft these, and take the screenshots from the demo farm.
   - **Submission options › Restricted capabilities:** the package asks for one, and the Store wants a sentence for
     it:
     - `runFullTrust`: "Farm Stories is a desktop app. It runs its own local engine, a bundled Python program, which
       keeps the farm's records in a file on this computer and serves the app's pages on localhost."
     - (`unvirtualizedResources` was asked for until 14 Dec 2026 and refused. It isn't needed: the farm file and its
       backups are in folders the farmer chooses, Documents by default, which the Store never redirects. What the
       app keeps in AppData becomes the package's own and goes when the Store app is uninstalled: the recent-farms
       list, the demo farm, this computer's copy of a farm on a server, the remembered backup password, and the email
       and AI keys. Each comes back by opening the farm again or typing it in. The farm on a server is on the
       server; only changes not yet sent are at risk, so send them before uninstalling. Switching from the .exe or
       .msi to the Store: the Store app still reads what they left in AppData.)
6. **Submit.** Certification usually takes one to three working days. If it is refused, the reason comes by email.
   Claude can fix what it asks.

**Each new version:** upload the new `.msix` (from that version's Windows build) as a new submission. The Store sends
it to everyone who installed from the Store.

## 2. SignPath Foundation (the downloaded installers)

1. **Turn on two-factor sign-in** on GitHub for everyone in the hearthewild organisation. SignPath requires it.
2. **Apply** at [signpath.org/apply](https://signpath.org/apply) for the project
   `https://github.com/hearthewild/farm-stories`.
   - Licence: AGPL-3.0-or-later.
   - Releases: the GitHub releases page.
   - Code signing policy: the `CODE_SIGNING_POLICY.md` link.

   SignPath checks the project by hand, which can take a few weeks.
3. **Once approved**, sign in to SignPath (with two-factor sign-in) and set up the project, or ask SignPath to:
   - Project slug: `farm-stories`.
   - Trusted build system: **GitHub.com**, linked to `hearthewild/farm-stories`.
   - Signing policy slug: `release-signing`, with yourself as the approver.
   - Artifact configuration slug: `default`. Paste the contents of
     [.signpath/artifact-configurations/default.xml](../.signpath/artifact-configurations/default.xml); its editor
     checks it.
4. **Give GitHub the keys.**
   - In SignPath, make an API token for a CI user who may submit requests.
   - In GitHub (**Settings › Secrets and variables › Actions**), add the secret `SIGNPATH_API_TOKEN` (the token) and
     the variable `SIGNPATH_ORGANIZATION_ID` (from SignPath's organisation settings).
   - Signing switches on as soon as `SIGNPATH_ORGANIZATION_ID` is set.
5. **Remove the line** "(Applied for in December 2026…)" from `CODE_SIGNING_POLICY.md`.

**Each new version:**
- The tag's Windows build sends the two installers to SignPath, and you get an email to approve the request.
- Approve it within about 5¾ hours of the build. That is GitHub's limit for one waiting job.
- Once approved, the signed installers go to the draft release.
- If the time runs out, run the Windows build for the tag again: **Actions › Windows installer › Run workflow**, then
  choose the tag.

## What farmers see, before and after

| | Today | From the Store | Signed download |
|---|---|---|---|
| Publisher shown | Unknown publisher | Hear The Wild (your Store name) | SignPath Foundation |
| "Windows protected your PC" | Yes | Never | Rarely, fading as more people install |
| Updates | Download each version | By themselves | Download each version |

## Moving to an organisation later

Nothing has to be published again.

- **Microsoft Store:** an app can be moved to another Partner Center account (for example a company account made
  later) by asking Partner Center support (Help + support › New request › "Transfer an app"). The app keeps its Store
  listing, its reviews and the people who installed it, and their updates keep coming. Both accounts' owners confirm
  the move.
- **SignPath Foundation:** the certificate is the Foundation's, not the owner's, so there is nothing to move. If the
  GitHub organisation or repository changes, update the project's repository link in SignPath.
- **Apple and Google Play,** for the other apps, work the same way: Apple moves apps between developer accounts with
  "App Transfer" in App Store Connect, and Google Play with "App transfers" in Play Console (see
  [GOOGLE-PLAY.md](GOOGLE-PLAY.md)).
