# Run your farm on a server of your own

Farm Stories keeps your farm in one file on your own computer, and the phone syncs with that computer over the farm
Wi-Fi. That works until the computer is closed, or you are away from home. This guide puts the same engine on a small
server you control (a cloud VM from any provider, or a box at home), so the phone and a browser can reach the farm at
any time, privately.

Nothing here uses a service run by the Farm Stories project. You choose the provider; the farm stays yours.

Contents: [1. Two ways to run it](#1-two-ways-to-run-it) · [2. Keep it private](#2-keep-it-private) ·
[3. What you need](#3-what-you-need) · [4. Set up the server](#4-set-up-the-server) ·
[5. The private network and HTTPS](#5-the-private-network-and-https) · [6. Backups](#6-backups) ·
[7. Moving the farm: hand and back](#7-moving-the-farm-hand-and-back) · [8. Phone and browser](#8-phone-and-browser) ·
[9. With Docker instead](#9-with-docker-instead) · [10. What is different on a server](#10-what-is-different-on-a-server) ·
[11. Worked example: AWS](#11-worked-example-aws) · [12. Costs](#12-costs) · [13. Safety checklist](#13-safety-checklist) ·
[14. Taking it down](#14-taking-it-down)

## 1. Two ways to run it

| | **Computer home, server stands in** (recommended with a computer) | **Server is home** |
|---|---|---|
| Where the farm file lives | On your computer. Before you close it, `farm-server.sh hand` sends the farm to the server; `farm-server.sh back` brings it home | On the server, for good |
| Works with no internet | Yes, on the computer (the server copy is idle then) | No |
| Speed of the desktop app | Full speed (local) | Every screen goes over the internet |
| Heavy work (drone maps, satellite pictures, the computer's AI model) | On your computer | On the server: needs a bigger one |
| Something to remember | `hand` before closing the computer, `back` after opening it | Nothing |
| Only one copy is ever written | Yes: while the farm is away, the file on your computer is renamed `farm.gpkg.on-server`, so nothing can open it | Yes |

Both use the same server set-up. For "server is home", do one `hand` and never `back`; point the desktop app at the
server in **Settings › Your farm › Connect to a farm on another computer**.

## 2. Keep it private

Put the engine on a **private network**, never on the open internet:

- The pairing code is a shared secret built for the farm Wi-Fi: there is no lock-out after wrong guesses yet.
- A farm has **two codes**, both kept inside the farm file. The **pairing code** is for phones and browsers: they log,
  sync and read. The **computer code** is for your computers only: copying the whole farm, moving it between the
  server and a computer, and the vault's locked keys take only that code. Give phones the pairing code, never the
  computer code. On the server, `farmstories computer-code /srv/farmstories/farm/farm.gpkg` prints it (run it as
  the `farm` user); on a computer, **Settings › Your farm** shows it. A computer that sent the farm to the server
  finds it on its own.
- `GET /sync/hello` answers without a code (it tells the phone it found a farm), and it says the farm's name.
- The farm file holds people, wages, land papers' facts and exact places.

Choose one:

| Private network | Good | Less good |
|---|---|---|
| **Tailscale** (recommended) | Free for personal use; apps for every phone and computer; no ports to open on the server; real HTTPS names (`*.ts.net`) and `tailscale serve`; Tailscale SSH, so no SSH keys to manage | A company coordinates which devices may connect (it never sees the farm data: traffic is end-to-end WireGuard). Self-host the coordinator with **Headscale** if you want none |
| **WireGuard** by hand | No third party at all | Open one UDP port; make and copy a key for every device; HTTPS needs your own certificate (Caddy, below) |
| Your farm LAN only (server at home) | Simplest | Not reachable from away |

## 3. What you need

- **A Linux server**: any provider (AWS, Hetzner, DigitalOcean, OVH, Oracle, Azure, Google Cloud...) or a computer at
  home (a mini PC, a Raspberry Pi 4/5: 64-bit). Debian 12+ or Ubuntu 22.04+ for the script below; anything with
  Docker for section 9. ARM (Graviton, Ampere, Pi) and x86 both work.
- **Size**: 1 vCPU and 1 GB of memory is enough for the engine alone (it uses about 100–200 MB; the unit caps it at
  350 MB). Disk: twice your farm folder (farm file + photos and papers) plus 5 GB.
- **Python 3.10+** on the server (Debian/Ubuntu have it).
- **A backup store**: another disk or folder, or any S3-compatible bucket (section 6).
- On your computer: `bash`, `ssh` and `rsync` (macOS and Linux have them; Windows: use WSL, not yet tested).

## 4. Set up the server

On the server, as an administrator, from a copy of this repository's `deploy/` folder:

```bash
sudo bash deploy/setup-server.sh
```

On a server that already runs other things (a website, MQTT), use `sudo bash deploy/setup-server.sh --own-python`
instead: it installs **no** system packages. The farm user gets its own Python 3.12 from
[uv](https://docs.astral.sh/uv), kept in its own home, so the system's Python, SQLite and other packages stay
exactly as they are. (Plain `apt-get install python3-venv` can upgrade the system Python to match; check with
`apt-get -s install python3-venv` first.)

It makes:

- a user `farm` with no password and no administrator rights, except starting and stopping its own services
  (`deploy/systemd/sudoers-farmstories`);
- `/srv/farmstories/` with `farm/` (the farm while it is here), `engine/`, `deploy/`, `venv/` (Python), `home/`,
  `restore/`, and `server.env` (settings, from `deploy/server.env.example`);
- an own-key lock for backups, `/srv/farmstories/home/backup.key` (section 6);
- the systemd units:
  - `farmstories.service`: the engine, `python -m farmstories serve ... --host 127.0.0.1 --port 8788 --remote`. It
    runs only while `/srv/farmstories/farm/HELD` exists (the hand-over makes it), is limited to 350 MB of memory and
    half a CPU, restarts on failure, and stops cleanly (the farm file's log is folded back).
  - `farmstories-snapshot.timer`: a backup every 6 hours while the server holds the farm.
  - `farm-door.service` (optional): see section 7.

It opens no ports and installs no network. Fill in `FARM_BACKUP_TO` in `/srv/farmstories/server.env`.

The engine itself (and its Python packages) arrives with the first `hand` from your computer, so the server always
runs exactly the engine your computer runs and the farm file's version always matches.

## 5. The private network and HTTPS

### With Tailscale

1. Make a Tailscale account; install Tailscale on your phone and computer and sign in.
2. In the Tailscale admin console: **DNS** › turn on **MagicDNS** and **HTTPS certificates**. HTTPS certificates are
   public records, so the server's name will be visible in certificate logs: use a plain name like `farm-server`,
   never the farm's name.
3. In **Access controls**, add a tag for the server and let your devices reach it with SSH as `farm` only:

   ```json
   "tagOwners": { "tag:farm-server": ["autogroup:admin"] },
   "ssh": [
     { "action": "accept", "src": ["autogroup:member"], "dst": ["tag:farm-server"], "users": ["farm"] }
   ]
   ```

   (Keep the rules already there; add these beside them. A tagged device's key doesn't expire.)
4. On the server:

   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh        # or the package steps on tailscale.com/download
   sudo tailscale up --ssh --hostname farm-server --advertise-tags=tag:farm-server --accept-dns=false
   ```

   Open the sign-in link it prints. `--accept-dns=false` leaves the server's own DNS alone. On a server that also
   runs Docker or its own firewall rules, add `--netfilter-mode=off` so Tailscale adds no firewall rules of its own
   (see "Sharing a server" below).
5. Publish the engine on the private network only, with a real HTTPS certificate:

   ```bash
   sudo tailscale serve --bg --https=8787 http://127.0.0.1:8788
   ```

   Port 8787 is the one the phone app adds by itself, so the phone's address is just
   `https://farm-server.<your-tailnet>.ts.net`. Never use `tailscale funnel` for this: that is public.

### With WireGuard (or another network without HTTPS)

Bind Caddy to the server's WireGuard address only and let it proxy to `127.0.0.1:8788`:
`deploy/caddy/Caddyfile.example`. For the certificate, use a name you own with Caddy's DNS challenge, or `tls
internal` and install Caddy's root certificate on each phone and computer.

### Sharing a server with other services

The farm can live on a server that already runs something else (for example a Hear The Wild station server). Nothing should
clash:

- **Ports**: the engine listens on `127.0.0.1:8788` only; `tailscale serve` uses port 8787 on the Tailscale address
  only. Check both are free first: `ss -ltnu | grep -E ':878[78]\b'` prints nothing.
- **Firewall and DNS**: `--netfilter-mode=off --accept-dns=false` keep Tailscale out of Docker's firewall rules and
  the server's DNS. Tailscale's own range (100.64.0.0/10) must not overlap the server's networks (`ip route`).
- **Memory**: the units squeeze the engine from 250 MB and cap it at 350 MB, and `OOMScoreAdjust=500` makes the
  kernel pick the farm before anything else if the whole server runs short. A health check that counts the kernel's
  out-of-memory kills will count the farm's too (it shows as `python`).
- **CPU**: half a core at most, lower priority; snapshots run at the lowest disk priority. On burstable cloud types
  watch the CPU credit balance once after setting up.
- **Disk**: the farm, its Python packages (~400 MB) and a snapshot's temporary copy. Grow the disk first if that
  would cross the server's own disk alert.
- **Python**: the engine has its own virtual environment. If `apt-get -s install python3-venv sqlite3 rsync socat`
  says anything other than "0 upgraded", use `setup-server.sh --own-python`, which leaves system packages alone.
- **Schedules**: the snapshot timer runs at 00:20, 06:20, 12:20 and 18:20; move it (`systemctl edit
  farmstories-snapshot.timer`) if the server's own backups run then.
- **The home line**: the first `hand` sends all photos and papers. If something else at home needs the upload (a
  streaming microphone, a video call), set `FARM_BWLIMIT=500` (KB/s) in your computer's `server.env`.

## 6. Backups

`python -m farmstories.snapshot` (in the engine) makes them. The timer runs it every 6 hours, and the hand-over runs
it at each `hand` and `back`, only while the server holds the farm:

1. a copy of the farm file with SQLite's backup API (safe while the engine is running), then an integrity check,
   then gzip;
2. locked with the own key (AES-256-GCM, format FSS1) if `FARM_BACKUP_KEY` is set, so the store only ever holds
   locked files;
3. kept as `snapshots/YYYY/MM/farm-YYYYMMDD-HHMMSS.gpkg.gz.fss`, and the month's first also as
   `monthly/farm-YYYYMM.gpkg.gz.fss`;
4. photos and papers not yet in the store go to `media/` (each locked the same way). The vault never leaves your
   computer.

**Where** (`FARM_BACKUP_TO` in `server.env`): one place or several, separated by spaces, in double quotes. Each is
written every time; if one is down (no network, a full disk) the others still get the snapshot. Restores read the
first that has it, so put the nearest first. The usual pair is a folder on the server, for quick restores, and one
somewhere else, in case the server is lost:

```
FARM_BACKUP_TO="/srv/farmstories/backups s3://my-farm-backups/farm-stories"
```

| Store | Setting |
|---|---|
| A folder on the server (made by the setup) | `/srv/farmstories/backups` |
| Google Drive, OneDrive, Dropbox, SFTP, and the other services [rclone](https://rclone.org) reaches | `rclone:REMOTE:path`, after `apt-get install rclone` and `sudo -u farm -H rclone config` once |
| Another disk or a mounted NAS | `FARM_BACKUP_TO=/mnt/backup/farm-stories` (and add it to the snapshot unit: `systemctl edit farmstories-snapshot.service`, `[Service] ReadWritePaths=/mnt/backup/farm-stories`) |
| AWS S3 | `FARM_BACKUP_TO=s3://bucket/farm-stories`, `FARM_S3_REGION=...` |
| Cloudflare R2 | the same, with `FARM_S3_ENDPOINT=https://<account id>.r2.cloudflarestorage.com` |
| Backblaze B2 | `FARM_S3_ENDPOINT=https://s3.<region>.backblazeb2.com` |
| Wasabi, Hetzner, MinIO, any S3-compatible | its endpoint in `FARM_S3_ENDPOINT` |

S3 credentials come the usual way: the server's own role (AWS), or, for other providers, a key in
`/srv/farmstories/home/.aws/credentials` (owner farm, mode 600). Keep keys out of `server.env`: its settings are handed
to the engine, which faces the network.

**Size.** Every snapshot is kept for a week, then one a day for a month (`FARM_KEEP_ALL_DAYS`, `FARM_KEEP_DAYS`),
then one a month for a year. Photos and papers are kept once each. A farm file of 130 MB compresses to about
20 MB, so a farm with 1.6 GB of photos needs about 3 GB in each store, growing with the photos. That fits in a free
Google Drive (15 GB) for a while, but a bucket has no ceiling.

**Moving to another provider or region.** The store holds plain files named by date, the same everywhere. Copy them
across (`aws s3 sync s3://old s3://new`, or `rclone copy OLD: NEW:`), change `FARM_BACKUP_TO`, and run one
snapshot. Nothing else changes. If the old provider has already gone, the folder on the server still has everything:
copy that instead.

**The own key.** `setup-server.sh` makes it. Copy it into your password manager straight away:
`scripts/farm-server.sh copy-key` puts it on your computer's clipboard without showing it. Without the key no locked
snapshot can be opened, and a new key never replaces an old one (older snapshots would stay locked for good).
Leave `FARM_BACKUP_KEY` empty to rely only on the store's own encryption.

**How long.** Folder stores: the snapshot tool keeps `FARM_KEEP_DAYS` (30) of snapshots and `FARM_KEEP_MONTHS` (12)
monthly copies. Buckets: better to let the bucket do it (lifecycle rules, section 11) so the server needs no right to
delete anything (`FARM_PRUNE=0`).

**Restore: copy first, then switch.** Nothing ever overwrites the farm.

```bash
scripts/farm-server.sh restore            # the newest; or a name from `farm-server.sh status`
```

brings it back beside your farm as `Restored farm YYYY-MM-DD HHMM.gpkg`, checked. Open it in Farm Stories to look;
switch to it only if it is the one you want. If the server itself is gone, run the tool on any computer with the
engine and the key: `FARM_BACKUP_TO=... FARM_BACKUP_KEY=... python -m farmstories.snapshot get latest out.gpkg` and
`... get-media out.media`.

Try one restore after setting up. A backup never restored is a hope, not a backup.

## 7. Moving the farm: hand and back

**From the app.** Settings › Where is my farm lists where the farm lives, in order: the home that is in charge, then
this computer's copy and each phone. "Make this computer the home…" moves the farm off the server (it lets go
cleanly when it answers; if it is gone, this computer's copy becomes the farm), and "Make the server the home again…"
sends it back. The commands below do the same from a terminal. Changes the farm refused earlier stay in the list on this
computer after the move: write them down and enter them again, then let them go.

**A farm restored from a backup** takes changes again, also when it lived on a server when the backup was made. The app and
`snapshot get` then warn that the farm may still be in use there: two farms that both go on can't be joined later. Phones
notice the restored farm and send it once more what the backup is too old for: money, work, harvests, notes, diary pages,
photos they still have, plants and shapes. (Phones and the computer both need the version after 0.9.10 for all of it.)

**If the connection is lost while the farm moves**, nothing is sent twice and no farm is lost. Where is my farm says that
it isn't sure the farm arrived, and offers **Send it again**; or, when the server will not come back, **The server is gone:
keep the farm here…**. Until you choose, nothing can be saved here, so the
farm can't go on in two places.

**Working on the copy.** While the server is the home, the desktop makes your changes on its own copy at once and
sends them behind the scenes (it needs the server to run the same version: the server and the copy then make the same
ids for the same change). Phones send within about ten seconds and fetch only what changed.

On your computer, `~/.config/farmstories/server.env`:

```bash
FARM="$HOME/Documents/Farm Stories/farm.gpkg"
FARM_SERVER=farm@farm-server
FARM_REMOTE=/srv/farmstories
FARM_URL=https://farm-server.<your-tailnet>.ts.net
FARM_DOOR=0
```

| Command | What it does |
|---|---|
| `scripts/farm-server.sh hand` | Refuses if the farm is open (quit Farm Stories first). Makes a clean, checked copy; renames your farm file to `farm.gpkg.on-server`; sends this engine, new photos and papers (never the vault) and the copy; the server checks it, keeps its previous copy as `farm.gpkg.previous`, switches it in and starts serving; a snapshot. Any failure undoes the rename and leaves the server as it was |
| `scripts/farm-server.sh back` | Stops the server's engine (cleanly), a last snapshot, brings the farm and new photos home into a temporary file, checks it, moves your old copy to `Old copies/farm.before-server-DATE.gpkg` (the three newest are kept) and only then switches it in |
| `scripts/farm-server.sh status` | Who holds the farm, the services, the server's disk, the newest snapshots |
| `scripts/farm-server.sh snapshot` | A snapshot now |
| `scripts/farm-server.sh restore [NAME]` | Section 6 |

**One address (optional).** With `FARM_DOOR=1` here and `FARM_DOOR_TO=<computer's private IP>:8787` in the server's
`server.env`, the server passes requests on to your computer while the computer holds the farm (if it is awake). The
phone and browser then always use the server's address. The computer's engine sees the server's private address, not
"this computer", so the vault and undo stay on the computer's own screen. Photos from a phone at home then travel to the
server and back: slower than the farm Wi-Fi, but one address.

## 8. Phone and browser

**Phone**: install your private network's app (Tailscale) and sign in. In Farm Stories, **Sync**: address
`https://farm-server.<your-tailnet>.ts.net`, and the farm's usual pairing code (it travels inside the farm file, so a
paired phone keeps it).

**Browser**: build the desktop app for a sub-path and serve it from the same address, so it needs no special
permission to talk to the engine:

```bash
cd app && npx vite build --base /app/ --outDir /tmp/farm-app      # on your computer
rsync -a --delete /tmp/farm-app/ farm@farm-server:/srv/farmstories/app/
# on the server, once:
sudo tailscale serve --bg --https=8787 --set-path /app /srv/farmstories/app
```

Open `https://farm-server.<your-tailnet>.ts.net:8787/app/` on a device in your private network; in **Settings › Your
farm**, give the same address and the pairing code. In a browser the vault and undo list are not offered (section 10).

## 9. With Docker instead

`deploy/docker/`: an image with the engine and its packages (Python 3.12, about 620 MB, mostly rasterio's GDAL and
boto3), and a compose file. It runs as user 10001, so the folders it writes to belong to that user.

```bash
sudo mkdir -p /srv/farmstories/farm /srv/farmstories/home /srv/farmstories/backups   # never in the repository
# copy farm.gpkg and farm.media into farm/ (never the .vault), then
sudo chown -R 10001:10001 /srv/farmstories/farm /srv/farmstories/home /srv/farmstories/backups
sudo install -m 640 -o root -g 10001 deploy/server.env.example /srv/farmstories/server.env   # edit FARM_BACKUP_TO
cd deploy/docker && docker compose up -d --build
docker compose run --rm snapshot python -m farmstories.snapshot new-key   # once: keep a copy of the key
```

The engine answers on `127.0.0.1:8788`; publish it with `tailscale serve` or Caddy as in section 5. Check it with
`curl http://127.0.0.1:8788/sync/hello` (the farm's name) and `docker compose ps` (healthy after a minute).

Snapshots: `docker compose run --rm snapshot` from a host timer or cron, with settings in
`/srv/farmstories/server.env`. The snapshot container sees `/srv/farmstories/home` (the backup key, and
`.aws/credentials` for S3) and `/srv/farmstories/backups` (a folder store) at the same paths as a systemd server, so
the same `server.env` works for both; a folder store anywhere else needs its own line under `volumes:`. Restore with
`docker compose run --rm snapshot python -m farmstories.snapshot get latest /srv/farmstories/backups/restored.gpkg`.
`FARM_DIR`, `FARM_HOME_DIR`, `FARM_BACKUPS` and `FARM_ENV` move the farm, the home folder, the folder store and the
settings file. `docker compose stop` gives the engine 90 seconds to fold its write-ahead log back into the farm file.

Docker suits "server is home" best. For hand and back, set `FARM_START`, `FARM_STOP` and `FARM_SNAP` in your
computer's `server.env` to the compose commands (the `farm` user then needs to run Docker, which is close to root:
think twice).

## 10. What is different on a server

`serve --remote` (the units and the image use it):

- **Nothing counts as "this computer."** Behind a proxy every request would look like it comes from the server
  itself, so the vault is refused there, and the list of recent changes and undo answer only a computer using the
  farm (with the farm's computer code), never a phone or a browser. Use them on the computer.
- **Jobs that need your farm's own network or a computer wait:** the weather station over SSH, satellite pictures, the
  computer's backups (the server has its own, section 6), and email alerts (the saved password opens only on the
  computer where it was typed). They catch up when the farm is back on your computer: the station copies every
  record since the last one. **For the weather station there is a better way: let it send its readings to the
  server** (below), so the weather keeps coming while your computer is off.
- **Birds, iNaturalist and the farm's day** keep going on the server: it collects Hear The Wild's birds every hour,
  your iNaturalist sightings every 30 minutes, and writes the farm's day in the journal every 30 minutes.

### The weather station sends its own readings

A WeeWX station (on a Raspberry Pi, say) can send its readings to the farm itself, every 5 minutes. It needs to reach
the server: put the Pi on the same private network (section 5; `sudo tailscale up` on the Pi), and check with
`curl http://<farm server>:8787/sync/hello` from the Pi.

1. In Farm Stories: **Weather › Station and forecast › Let the station send its readings › Make the station's key**.
   The key is shown once. It can send weather readings and nothing else; a new key replaces the old one.
2. On the Pi, as the WeeWX user, copy `scripts/farmstories_station_upload.py` (Python 3, nothing to install) to
   `~/farmstories/`, and put the key in a file only that user can read:
   ```bash
   mkdir -p ~/farmstories && chmod 700 ~/farmstories
   printf 'FARMSTORIES_STATION_KEY=%s\n' 'fss_…' > ~/farmstories/station.env && chmod 600 ~/farmstories/station.env
   ```
3. Try it once, then add it to cron (`crontab -e`):
   ```bash
   set -a; . ~/farmstories/station.env; python3 ~/farmstories/farmstories_station_upload.py --url http://<farm server>:8787
   */5 * * * * set -a; . ~/farmstories/station.env; python3 ~/farmstories/farmstories_station_upload.py --url http://<farm server>:8787 >> ~/farmstories/upload.log 2>&1
   ```
   The first run sends the whole history (in batches; a big archive takes a few runs). After that it sends only
   what is new, and catches up by itself after a power cut. WeeWX's archive is opened read-only; nothing on the station
   changes. `--db` points at another archive (default `/home/weewx/weewx-data/archive/weewx.sdb`).

Readings sent this way and readings the computer copies over SSH land in the same place, so having both never counts
a reading twice. Wrong keys count with wrong pairing codes: after 20 in a minute the farm refuses all for that minute.
- **Journal entries** written while the farm is on the server are saved at once and read (by the AI you chose) when
  they reach a computer that can read them.
- The pairing code is never written to the server's logs.

## 11. Worked example: AWS

One way to do sections 3–6 on Amazon Web Services. Pick the Region nearest you that your account allows.

**Server.** An EC2 instance, Ubuntu 24.04 LTS, a small Graviton (ARM) type such as `t4g.small` (2 GB), with:

- an **encrypted gp3 disk** sized as in section 3;
- **IMDSv2 required**;
- a **security group with no inbound rules for the farm** (Tailscale needs none);
- an **instance role** with `AmazonSSMManagedInstanceCore`, so you can reach a shell from the AWS console's Session
  Manager without SSH, plus the backup policy below.

Burstable types: choose **standard** CPU credits so a busy day slows the server rather than adding charges.

**Bucket.** One private S3 bucket in the same Region, for backups only:

- versioning on;
- default encryption SSE-S3 with bucket keys;
- Block Public Access on (the default);
- a bucket policy that refuses anything but HTTPS (`aws:SecureTransport` false → Deny);
- optionally, server access logs to CloudWatch Logs.

Lifecycle rules (prefix as in `FARM_BACKUP_TO`):

```json
{"Rules": [
  {"ID": "snapshots-30-days", "Status": "Enabled", "Filter": {"Prefix": "farm-stories/snapshots/"},
   "Expiration": {"Days": 30}, "NoncurrentVersionExpiration": {"NoncurrentDays": 7}},
  {"ID": "monthly-13-months", "Status": "Enabled", "Filter": {"Prefix": "farm-stories/monthly/"},
   "Expiration": {"Days": 400}, "NoncurrentVersionExpiration": {"NoncurrentDays": 7}},
  {"ID": "media-old-versions", "Status": "Enabled", "Filter": {"Prefix": "farm-stories/media/"},
   "NoncurrentVersionExpiration": {"NoncurrentDays": 30}},
  {"ID": "unfinished-uploads", "Status": "Enabled", "Filter": {},
   "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 3}}
]}
```

**The role's backup policy**: add, read and list in that bucket's prefix only, and no delete (the lifecycle rules
delete):

```json
{"Version": "2012-10-17", "Statement": [
  {"Sid": "List", "Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::BUCKET",
   "Condition": {"StringLike": {"s3:prefix": ["farm-stories/*"]}}},
  {"Sid": "PutGet", "Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject", "s3:AbortMultipartUpload"],
   "Resource": "arn:aws:s3:::BUCKET/farm-stories/*"}
]}
```

If the server also runs other software in containers that can reach the instance role, those could read this bucket
too: that is what the own-key lock (section 6) is for.

**Then**: sections 4, 5, 7 and 8 as written. `server.env`: `FARM_BACKUP_TO=s3://BUCKET/farm-stories`,
`FARM_S3_REGION=<region>`, `FARM_PRUNE=0`.

**AWS costs** (Sydney list prices, December 2026; yours may differ):

| Item | Monthly |
|---|---|
| `t4g.small` on demand | ~$15 (less on a Savings Plan; free-tier offers change) |
| 10 GB encrypted gp3 | ~$1 |
| Public IPv4 address | ~$3.65 |
| S3, a few GB | ~$0.10 |

Already have a server? Then it is only the disk and S3.

## 12. Costs

The engine is light, so the cheapest Linux VM of most providers is enough (often $4–6 a month). A computer at home
costs only its power. Backups of a typical farm (a few GB) cost cents a month on any S3-compatible store. Tailscale is
free for personal use.

## 13. Safety checklist

- [ ] The engine listens on `127.0.0.1` only (`ss -ltnp | grep 8788`); nothing public on 8787/8788.
- [ ] Reached only through the private network (Tailscale serve, never Funnel; or Caddy bound to the WireGuard address).
- [ ] The server's name is not the farm's name (certificate logs are public).
- [ ] `server.env` is mode 640, root:farm; the backup key is mode 600, farm only, and a copy is in your password manager.
- [ ] Backups land (`farm-server.sh status`) and one restore was tried.
- [ ] The vault never left your computer (`ls /srv/farmstories/farm` shows no `.vault`).
- [ ] The server gets security updates (`unattended-upgrades` on Debian/Ubuntu).

## 14. Taking it down

`scripts/farm-server.sh back` first, so the farm is home. Then on the server:

```bash
sudo systemctl disable --now farmstories.service farm-door.service farmstories-snapshot.timer
sudo tailscale serve reset
sudo rm /etc/systemd/system/farmstories*.{service,timer} /etc/systemd/system/farm-door.service /etc/sudoers.d/farmstories
sudo rm -rf /srv/farmstories && sudo userdel farm
```

Keep or empty the backup bucket as you choose. Remove the server from your private network in its admin console.
