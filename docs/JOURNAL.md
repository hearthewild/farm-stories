# The journal

The journal is the main way people tell Farm Stories what happened. Write the
way you would tell a friend:

> Today on the farm it's a warm day and we expect rain based on the forecast.
> So we decided to plant twelve pepper vines, P1 variety, against the silver
> oaks in the upper row. In the evening we saw bees buzzing.

Behind the scenes nothing changes: the journal fills the same records the forms
and the phone do. It is a different way in, not a different farm.

## What happens to an entry

1. **Saved first.** The words go into the farm file (`journal` table) straight
   away, exactly as written. Nothing is ever changed or thrown away.
2. **Read when online.** Claude reads the entry with a short list of the farm's
   plants and places, and lists the facts in it. It only *finds*; the engine
   decides what to save (`engine/farmstories/journal.py`).
3. **Filed.** Each fact becomes an event, planting or spot, linked back to the
   entry (`attrs.journal_uid`), and a line in `journal_items` says what was
   saved.
   - Clear facts are saved at once: weather, sightings, hunches, work on named
     plants or places.
   - Unsure ones become a question with ready answers, e.g. *Which silver
     oaks?* → *The first 12 silver oaks with nothing climbing yet* / *Save it
     without a place for now* / *Don't save this*.
   - A plant the farm doesn't know is never guessed: the work is kept on the
     farm as a whole.

## Honest by design

Every filed fact carries how it is known: `said` (written in the journal),
`seen`, `hunch`. Hunches are shown as *A hunch, not a fact*. The reader is told
never to add anything the entry doesn't say.

## Privacy

Sent to Claude: the entry's words, its date, and the living plants' labels,
nicknames, kinds and areas. Never sent: land records (owners, survey numbers,
patta), threatened species, the farm's name, positions. Each farm uses its own
Claude account: your own API key in Settings › AI (see [AI.md](AI.md)), or `ant auth login` / `ANTHROPIC_API_KEY`.

## Models

| Setting | Model | Cost (approx.) |
|---|---|---|
| Default | a model on this computer (see Offline AI) | free |
| Claude | `claude-opus-5-5` | ~2 US cents an entry |
| Cheaper | `claude-haiku-5-5` | ~0.1 cent an entry |

Opus 5.5 requests turn on server-side fallback, so a safety decline is retried
on a suitable model instead of failing.

## Offline AI (the default)

**No AI reads the journal of a new farm** until the farmer switches on *Let an AI read what people write* in the
journal's settings. Until then, entries are kept as written and nothing is filed from them. A farm whose journal an AI
already read, from before 0.9.3, keeps reading.

Switched on, the default reader is a model on the farm's own computer, through [Ollama](https://ollama.com): free, and
nothing leaves the computer. Claude is the other choice, paid per entry. Farm Stories never downloads a model by
itself.

**Setting it up:** open the Journal's **⚙︎ Settings**. The **Offline AI** card checks:

- **Ollama:** is it installed, and is it running? If it isn't installed, the card gives the steps and a link to
  ollama.com.
- **This computer:**
  - its memory (on Apple silicon, shared with the graphics);
  - an NVIDIA card's own memory, where there is one;
  - the free disk where Ollama keeps models (`~/.ollama/models`, or `OLLAMA_MODELS`).
- **Each model:**
  - whether this computer can run it well, slowly, or "probably can't run this model well";
  - the model that suits it best;
  - Claude, when none fits.

**Offline models are heavy:** gigabytes to download, and they need a lot of memory.

| Model | Download | Memory to run well |
|---|---|---|
| qwen3:4b | 2.5 GB | 8 GB |
| qwen3:8b | 5.2 GB | 8 GB (16 GB comfortable) |
| qwen3:14b | 9.3 GB | 16 GB |

Sizes are from ollama.com; memory is from Ollama's own guide. The table lives in `engine/farmstories/offline_ai.py`
(`MODELS`).

**Downloading:** *Download…* shows the size, asks you to use Wi-Fi or a wired connection (not mobile data or a phone's
hotspot), and downloads only after *Yes, download*. Ollama does the download.

- The download is not offered when the disk is short (it needs the size plus 2 GB), or when the computer can't run
  the model.
- If it stops, pressing Download again carries on.
- Only the farm's computers can see this card or start a download, never a phone.
- On a farm whose home is its server, the journal is read there, so the card shows the server's numbers.

**Until a model is there**, the journal shows "No computer model yet":

- entries are kept and wait, with no error;
- once a model turns up, or Claude is chosen, reading starts by itself;
- a one-line notice says which model was found, and how many waiting entries it is reading.

## With no internet

If Claude can't be reached and the farm has a computer model set (Journal page, *With no internet*), that model reads the entry through Ollama on this computer. Nothing leaves the computer. Small models miss more, so their entries are marked `local:<model>`; check what they filed. Without a computer model, entries wait as before.

## Answering on the map

"Which trees?" can be answered by tapping the trees on the map: *Pick the … trees on the map* rings every tree of that kind with nothing climbing it, and **Save these** files the planting on the trees chosen. The number chosen must match the number in the entry.

## Not built yet

- A written "today's story" paragraph for each day, weaving in what was heard and the weather.
- The phone journal.
