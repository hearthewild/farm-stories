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
Claude account (`ant auth login` or `ANTHROPIC_API_KEY`).

## Models

| Setting | Model | Cost (approx.) |
|---|---|---|
| Default | `claude-opus-5-5` | ~2 US cents an entry |
| Cheaper | `claude-haiku-5-5` | ~0.1 cent an entry |

Opus 5.5 requests turn on server-side fallback, so a safety decline is retried
on a suitable model instead of failing.

## With no internet

If Claude can't be reached and the farm has a computer model set (Journal page, *With no internet*), that model reads the entry through Ollama on this computer. Nothing leaves the computer. Small models miss more, so their entries are marked `local:<model>`; check what they filed. Without a computer model, entries wait as before.

## Answering on the map

"Which trees?" can be answered by tapping the trees on the map: *Pick the … trees on the map* rings every tree of that kind with nothing climbing it, and **Save these** files the planting on the trees chosen. The number chosen must match the number in the entry.

## Not built yet

- A written "today's story" paragraph for each day, weaving in what was heard and the weather.
- The phone journal.
