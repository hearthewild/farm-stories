# Code signing policy

Farm Stories' Windows installers are signed so that Windows can show who made them, and so you can check that a file
is the one built here.

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by
[SignPath Foundation](https://signpath.org/).
*(Applied for in December 2026; until the application is approved, the Windows installers are not yet signed.)*

The Microsoft Store copy of Farm Stories is signed by Microsoft when the Store accepts it.

## What is signed

- Only `Farm-Stories-windows-setup.exe` and `Farm-Stories-windows.msi`, as attached to the releases of
  [hearthewild/farm-stories](https://github.com/hearthewild/farm-stories/releases).
- They are built by GitHub Actions ([windows.yml](.github/workflows/windows.yml)) from the source in this repository,
  at a version tag. Nothing built anywhere else is signed.
- The installers include unsigned files from other open-source projects (Python's own files are signed by the Python
  Software Foundation). Their licences are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Team roles

- **Committers and reviewers:** [members of the hearthewild organisation](https://github.com/orgs/hearthewild/people).
  A change from anyone else (a pull request) is reviewed by a member before it is merged.
- **Approvers:** [owners of the hearthewild organisation](https://github.com/orgs/hearthewild/people?query=role%3Aowner).
  An owner approves every signing request by hand, for each release.

Everyone in these roles uses two-factor sign-in on GitHub and on SignPath.

## Privacy

Farm Stories' [privacy policy](docs/PRIVACY.md) lists every outside service it uses, and what each is sent. There is
no account and no analytics, and the policy is shown in the installer before anything is installed.

## Reporting a problem

If a signed file looks wrong, or you think something was signed that shouldn't have been, write to
contact@hearthewild.org, or see [SECURITY.md](SECURITY.md).
