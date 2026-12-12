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

No. Anthropic's rules don't allow apps that other people install to use someone's Claude.ai subscription (Pro or
Max), or Claude Code's sign-in, unless Anthropic has approved the app. Apps like Farm Stories use an API key from the
Console. This holds even when each person would use their own subscription.

## What Claude is shown

Each feature sends only what it needs and never the farm's name, its place on the map, land records or threatened
species. For the planner, see [PLAN.md](PLAN.md); for the journal, [JOURNAL.md](JOURNAL.md); and
[PRIVACY.md](PRIVACY.md) for the whole picture.
