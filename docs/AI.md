# AI in Farm Stories, and bringing your own Claude key

Farm Stories works without any AI. Some features can use it: drafting a planting plan, writing the farm's story,
ideas for certification steps, reading a soil report or certificate into data, the Planner's helper, and reading
journal entries into records.

## One switch: Settings › AI

**Use AI on this farm** turns all of those on or off together. When it is off, nothing about the farm is sent to
Claude or to the computer model, and each of those features says "turn on AI in Settings first". A farm that has
never chosen has AI on, as before the switch existed; the journal reader has its own choice too (off for a new farm).

You can use two kinds of AI:

- **Claude** (Anthropic), over the internet, paid for with your own API key (below).
- **The computer model**, running on your own computer with [Ollama](https://ollama.com): free, and nothing leaves
  the computer. Set it up under Offline AI in the Journal's settings.

## Farm Stories ships without a key: bring your own

Farm Stories never comes with a Claude key, so nobody uses anyone else's account. Each person who uses Claude in
Farm Stories makes their own key, and Anthropic bills them directly for what they use.

### Get a key (about 5 minutes)

1. Open the **Claude Console**: <https://console.anthropic.com>. Sign in, or make an account. This is separate from
   a Claude.ai chat subscription: a Pro or Max plan doesn't include API use.
2. Under **Billing**, add a card and buy a little credit. US$5 is plenty to start. You pay only for what you use, and
   the Console shows each day's cost.
3. Optional but wise: under **Limits**, set a monthly spend limit, so a bill can never surprise you.
4. Under **API keys**, press **Create key**, name it "Farm Stories" and copy it. It starts with `sk-ant-` and is
   shown only once.
5. In Farm Stories, open **Settings › AI**, paste the key, press **Save**, then **Test**.

### Where the key is kept

On the computer where the farm lives, in your own private settings folder, readable only by you:

| Computer | File |
|---|---|
| Mac or Linux | `~/.config/farmstories/claude-api-key` |
| Windows | `%APPDATA%\Farm Stories\claude-api-key` |
| Your farm server | the same, in the home folder of the account that runs the farm |

It is **never** put in the farm file, its backups, the copies other computers keep, or on phones. Settings shows
only its last four characters. When the farm lives on your server, the key is kept on the server, because that is
where the AI runs.

**Remove** in Settings › AI deletes it. Treat it like a password: if it ever leaks, delete it in the Console
(API keys) and make a new one.

### Other ways to give the key (for people who run the engine themselves)

When no key is saved in Settings, the engine uses the `ANTHROPIC_API_KEY` environment variable, or a sign-in made
with `ant auth login` on that computer. A key saved in Settings wins over both.

## Can I use my Claude Pro or Max subscription instead?

Not inside Farm Stories. Anthropic's rules don't allow apps that other people install to use someone's Claude.ai
subscription (Pro or Max), or Claude Code's sign-in, unless Anthropic has approved the app. The features above use an
API key from the Console. This holds even when each person would use their own subscription.

What you can do is the other way round: add Farm Stories to **your own Claude Desktop**, and talk with Claude about the
farm there. Claude Desktop does the talking, with your own Claude account (Free, Pro or Max); Farm Stories never uses
it. See the next section.

## Use Claude Desktop instead (the Farm Stories connector)

Farm Stories comes with a small local connector, `farmstories mcp`: an [MCP](https://modelcontextprotocol.io) server
that Claude Desktop starts on your computer. Claude Desktop asks it about the farm while you talk, and can save a plan
for you to look at in the app.

### Set it up (about 3 minutes)

1. Install [Claude Desktop](https://claude.ai/download) and sign in with your own Claude account.
2. In Farm Stories, open **Settings › AI › Use Claude Desktop instead**. It shows the exact lines to paste, with a
   **Copy** button. They start this computer's Farm Stories engine, for example:

   ```json
   {
     "mcpServers": {
       "farm-stories": {
         "command": "/Applications/Farm Stories.app/Contents/Resources/engine/bin/python3",
         "args": ["-X", "utf8", "-m", "farmstories", "mcp"],
         "env": { "PYTHONPATH": "…" }
       }
     }
   }
   ```

3. In Claude Desktop, open **Settings › Developer › Edit Config**. It opens `claude_desktop_config.json`:

   | Computer | File |
   |---|---|
   | Mac | `~/Library/Application Support/Claude/claude_desktop_config.json` |
   | Windows | `%APPDATA%\Claude\claude_desktop_config.json` |

   Paste the lines. If the file already has `"mcpServers"`, add only the `"farm-stories"` part inside it.
4. Save, then **quit and restart Claude Desktop**. Farm Stories shows up among its tools.
5. Keep Farm Stories open while you talk, and ask, for example, "Look at my farm and suggest what to plant for birds
   before the rains."

After moving or reinstalling Farm Stories, copy the lines again: they name where its engine is.

### How it finds the farm

While a farm is open, Farm Stories notes its address on this computer (`http://127.0.0.1:8787`) and its pairing
code in your private settings folder, beside the API key: `~/.config/farmstories/this-computer.json` on a Mac or
Linux, `%APPDATA%\Farm Stories\this-computer.json` on Windows, readable only by you. The note goes when the farm
closes. The connector reads it at each question, so it follows whichever farm is open. Nothing goes in Claude
Desktop's config but where the engine is. When the farm lives on your server, the connector talks to this computer's
Farm Stories, which passes the plan on to the server.

For people who run the engine themselves: `farmstories mcp --farm FARM.gpkg` reads a farm file directly, read-only
(it can't save plans then), and `farmstories mcp --url URL` talks to an engine at URL with its pairing code in
`FARMSTORIES_CODE`.

### What the connector can see

| Tool | What Claude gets |
|---|---|
| `farm_layout` | The farm as a plan in metres from its south-west corner: size, each area's size, middle and outline, every plant's kind and place, what grows, the usual weather and each area's soil with the crops that fit it (the same as the planner sees, [PLAN.md](PLAN.md)) |
| `what_grows` | Each layer (canopy, sub-canopy, shrub…) with its kinds, how many grow and how many are planned |
| `usual_weather` | Rain and warmth by month, rain in a normal year; from your records, when the rains usually begin, when you usually plant and how long the growing season runs |
| `open_tasks` | Open tasks in the Planner: title, due day, priority, list, the first line of notes, steps done |
| `recent_journal` | Notes you wrote in the last 60 days (up to a year when asked), newest first: the day and the first 280 characters |

It **never** sees the farm's place on the map, its name, land records or threatened plants. The farm's name (and its
shorter forms, like the name without "Farm") becomes "the farm"; numbers that look like a map position become
"[place]"; a threatened plant's name becomes "[protected plant]", wherever they appear, journal notes and tasks
included. The farm's own day-book entries, photos, papers, the vault, money, people and the phones are not shared.

### What the connector can do

One thing: `propose_plan` saves a plan (overview, notes, years, months, plants to avoid and the planting lines) as a
**draft** in **Plan my farm**, marked as from Claude Desktop. Nothing is planted, put on the map or added to the
Planner until you accept lines there with the app's own buttons. It can't change or delete anything else.

### The AI switch

With **Use AI on this farm** off (Settings › AI), the farm answers none of the connector's questions and saves no
plans: Claude Desktop is told to turn AI on first.

## What Claude is shown

Each feature sends only what it needs and never the farm's name, its place on the map, land records or threatened
species. For the planner, see [PLAN.md](PLAN.md); for the journal, [JOURNAL.md](JOURNAL.md); and
[PRIVACY.md](PRIVACY.md) for the whole picture.
