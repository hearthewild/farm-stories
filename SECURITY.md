# Security

Farm Stories keeps a farm's private records: people, wages, land papers, exact places, and a locked vault. We take
problems that could expose them seriously.

## Reporting a problem

Please **don't open a public issue** for a security problem. Use the repository's **Security › Report a
vulnerability** form, which is private to the maintainers. Say what you found, how to see it happen, and what it
could expose. We aim to answer within a week, and to tell you when a fix is out. We will credit you if you wish.

## What to know about how Farm Stories is built

- **Phones and computers talk to the farm with a pairing code.** It is a shared secret for the farm's own Wi-Fi or a
  private network (such as Tailscale), never for the open internet. After 20 wrong codes in a minute, every code is
  refused for that minute.
- **The computer code.** Copying the whole farm, moving it between a server and a computer, undo on a server, and
  the vault's locked keys take a second secret, kept on the farm's computers only. A paired phone can log and read,
  but can't carry the farm off or replace it.
- **The vault** seals land papers and similar documents with AES-256-GCM, under a key made from the farmer's password
  with scrypt. It opens only on the farm's own computer, never on a phone or a server.
- **On the desktop**, the farm listens on the computer's Wi-Fi while the app is open, so phones can sync. Settings ›
  Your farm › **Only this computer** turns that off.
- **Self-hosting:** keep the engine behind a private network. [docs/SELF-HOSTING.md](docs/SELF-HOSTING.md) explains
  how, and what it assumes.

## Supported versions

During the beta, only the newest release gets fixes.
