# Study: a farm assistant you can talk to, in the app and on WhatsApp

Status: study, December 2026. Phase 1 built 13 Dec 2026 (docs/ASSISTANT.md). Tracked in the GitHub enhancement issue "A farm assistant you can talk
to: voice notes and WhatsApp".

## What was asked

A farmers' group that is trying Farm Stories said that on their farms almost everything happens on WhatsApp: workers
send bills, payments and updates there. They asked whether Farm Stories can take its information from WhatsApp, turn
voice notes into entries, and answer questions in plain conversation: a farm assistant that works like Siri.

## One assistant, two doors

```
 voice note / text / photo of a bill
        │                         │
  the app's mic button      WhatsApp message
        │                         │
        └──────► farm engine ◄────┘
                    │
        speech to text (Indian languages)
                    │
        Claude with the farm's own tools
          ├─ draft entries: journal, expense, wages paid, harvest, task done
          ├─ answer questions from the farm's records
          └─ (later) switch a valve, with the same safety rules
                    │
        "Save these 2 entries?"  ── yes ──► saved, marked with who sent it
```

Nothing is saved until a person says yes. Money especially.

## The pieces

### Speech to text

| | Sarvam (Saaras / Saarika) | Whisper on the farm's computer | AI4Bharat IndicConformer |
|---|---|---|---|
| Languages | 22+ Indian languages and mixed speech ("Kannada with English words") | Many; weaker in Kannada and Tamil | 22 Indian languages |
| Where it runs | Sarvam's servers in India | The farm's computer (whisper.cpp), nothing leaves | The farm's computer (needs a decent machine) |
| Cost | about ₹30 an hour of audio (published rate, check before use); a 20-second note costs a few paise | Free | Free (open model) |
| Recommendation | **Default**: best for how workers really talk | The "nothing leaves the farm" choice, like the computer models today | Try later as the offline choice for Indian languages |

Claude doesn't take audio itself, so speech always goes to one of these first.

### Understanding and answering: Claude with the farm's tools

The engine already has every function needed: `journal.save_entry`, `expenses.add` (with receipts), the registers in
`book.py`, tasks, harvest, the planner's assistant (`assistant.py`) and the Claude Desktop connector's read-only tools
(`connector.py`). The assistant gives Claude these as tools:

- **Write (drafts only):** add a journal note, an expense or a bill, wages paid to a worker, a harvest, a task done.
- **Read:** spending this week or month, who was paid what, what was harvested, what's due, the weather, how much
  each zone needs.
- **Photos:** a picture of a bill is read the way `docread.py` reads papers today, and becomes an expense draft with
  the photo attached as its receipt.

### WhatsApp

Only the official **WhatsApp Business Platform (Cloud API)**. The unofficial "WhatsApp Web" bots break WhatsApp's terms
and get numbers banned: not for a farm's main contact.

What it needs:
- A Meta business account and an app, and a phone number used only for this (it can't also be on normal WhatsApp).
- A public HTTPS address for WhatsApp to send messages to (a webhook). Farm servers sit behind a private link, so a
  small relay on a public server forwards them.
- Voice notes and photos arrive as media ids; the relay downloads them with the app's token.

Cost (India, as of late 2026; check Meta's rate card): messages people send in are free. Replies within 24 hours of
their message are "service" messages: the first 1,000 a month per number are free, then charged. Messages Farm
Stories starts itself (a reminder the next morning) need an approved template and cost about ₹0.15 each (utility).
For a group of 25 farms this is a few hundred rupees a month at most.

Rules: since 15 January 2026 WhatsApp bars general-purpose AI chatbots from the Business Platform. A farm assistant
that only keeps a farm's records and answers about that farm is a business use and is allowed, so it must stay on the
farm's work and decline anything else.

### Who can do what

The owner adds each worker's WhatsApp number with what they may do: a worker can send work done, bills and photos,
but can't ask about the farm's money; a partner can ask anything. A number nobody added gets a polite "this number
isn't on a farm".

## Privacy: a decision for the owner

Farm Stories promises today that the AI is never sent people's names or money (`docs/AI.md`). This assistant can't
keep that promise: "paid Murugan ₹600 for weeding" is a name and money. So:

- It is off until the farm turns it on, and Settings says plainly what goes where: the voice to Sarvam (in India), the
  words to Claude, the message through Meta.
- A farm that wants nothing to leave can use Whisper and a computer model instead (slower, less accurate in Kannada
  and Tamil, no WhatsApp).
- Workers are told their messages go into the farm's records (India's DPDP Act asks for this).

## Hosting: who runs the WhatsApp number

- **For the group:** one number for the whole group, run by Hear The Wild on the existing server, sending each
  message to the right farm by the sender's number. Easiest for farmers; we pay the (small) bills and hold the token.
- **For anyone installing it themselves:** they bring their own Meta app and number and paste its token in Settings.
  Harder, but nothing goes through us.

Start with the first for the group and document the second.

## For the demo

1. **In the app:** press the mic, say in Kannada or Tamil "paid two people ₹600 each for weeding today, and bought
   two bags of neem cake for ₹900". The app shows two drafts, the presenter taps Save, and they appear in the book.
2. **On WhatsApp:** with Meta's free test number, which can message a handful of phones registered in advance: a
   volunteer sends a voice note, gets back "Save these? 1 = yes", replies 1, and the entry appears on the projector.
3. **Ask:** "How much did we spend on labour this month?" and "What should I water tomorrow?", answered from the farm.
4. **A photo of a bill** becomes an expense with the photo attached.

Use the demo farm, not a real one. A real number for the group (and Meta's business verification, which can take
days) is for after the demo.

## Rough plan

| Phase | What | Size |
|---|---|---|
| 1 (for the demo) | Assistant with draft-and-confirm tools for journal, expense, wages, harvest, task done, plus read questions; mic button on phone and desktop; Sarvam speech; WhatsApp relay on Meta's test number | about 2 weeks |
| 2 | A real WhatsApp number for the group, worker numbers and what each may do, photos of bills, replies in the sender's language | 1–2 weeks (plus Meta's verification) |
| 3 | Spoken replies (text to speech), morning reminders on WhatsApp, the offline choice (Whisper / IndicConformer + computer model) | 2 weeks |
| 4 | Switch valves by voice ("motor on for 30 minutes"), always with a yes and the device-control safety rules | after device control |

## Questions to settle

- The privacy decision above.
- Which languages first (Kannada, Tamil, Telugu?).
- Does the group want one shared number, or each farm its own?
