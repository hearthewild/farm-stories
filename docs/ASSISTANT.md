# The farm assistant: talk to the farm, in the app and on WhatsApp

Say or type what happened, or ask about the farm. The assistant answers from the farm's own records and drafts the
entries for you to check: **nothing is saved until you press Save** (or answer yes on WhatsApp). Why it's built this
way: docs/studies/VOICE-AND-WHATSAPP.md.

- "Paid Ravi and Selvi 600 each for weeding today": two work days with their wages (which also go into the books as
  Labour).
- "Bought two bags of neem cake for 900": an expense.
- "Harvested 12 kg of pepper", "finished mulching the pepper": a harvest, a to-do ticked off.
- "Open the zone A valve for 20 minutes": a switch (docs/SWITCHES.md), after you say yes.
- "How much did we spend on labour this month?", "who is still owed wages?": answered from the records.

## Turn it on

Desktop: **Farm › Farm assistant › Turn on the farm assistant**. It is off until you do.

What goes where, which is your choice and between you and those services:
- What you say, with names and amounts, and a summary of the farm's records (people and their wages, money and work
  of the last weeks, this year's harvests, open to-dos, switches) go to the AI chosen in **Settings › AI**: Claude with
  your own key, or the model on your computer. The farm's name and place are never sent.
  A small computer model (like llama3.2) often misses entries; Claude, or a model of 14B or more, does much better.
- Voice notes go to the speech service you choose (below).
- WhatsApp messages go through Meta.

## Voice notes

In the assistant's **Settings**:
- **Sarvam** (sarvam.ai, in India): English, Tamil, Kannada and 20 more Indian languages, mixed speech too. Make a key
  at dashboard.sarvam.ai and paste it; it's kept on the farm's computer only (`~/.config/farmstories/sarvam-api-key`).
  About ₹30 an hour of audio.
- **Whisper on this computer**: nothing leaves it; good in English, weaker in Tamil and Kannada. Needs
  `pip install faster-whisper` in the engine's Python (the model is fetched on first use).

The microphone is the 🎙️ button: tap, speak, tap ■ to send. On the phone it's on the Farm screen ("Tell the farm"),
whenever the phone can reach the farm.

## WhatsApp

People message the farm's WhatsApp number (text or voice notes) and get answers there, with **Save** and **Don't
save** buttons for drafts (or reply yes / no, also in Tamil and Kannada).

You need, from Meta (developers.facebook.com, your own account):
1. An app with the **WhatsApp** product, and a phone number for the farm (Meta's free test number works for trying
   it, with a few phones you add in Meta's API Setup).
2. From **API Setup**: the phone number id and an access token (a permanent one from a system user for real use).
3. From **App settings › Basic**: the app secret.
4. A **public HTTPS address** that reaches the farm's engine, for Meta to send messages to: for a farm on a server,
   its address; for a farm on a computer, a tunnel (Tailscale Funnel or Cloudflare Tunnel) to the engine's port.
   In Meta's **WhatsApp › Configuration**, set the callback URL to `https://<that address>/whatsapp/webhook`, the
   verify token to the one you type in Farm Stories, and subscribe to **messages**.

In Farm Stories: Farm assistant › Settings › WhatsApp: paste the phone number id, token and app secret, choose a verify
token, Save, then tick **Answer WhatsApp messages**. Add each person who may message the farm, with their number:
- **Worker**: tells the farm what happened (work, bills, harvests); isn't told about the farm's money; can't switch.
  When the owner has turned on **Workers' entries wait for my OK** (docs/ROLES.md), a worker's **Save** sends the bill,
  work day or harvest to the owner instead, and WhatsApp answers "⏳ Sent to the owner for their OK". Tick **trusted**
  for a worker whose entries should be saved straight away.
- **Owner or partner**: anything, including money questions and switches.

Anyone else who messages the number is told politely that it isn't on a farm. WhatsApp allows assistants that serve
one business, not general chat, so the assistant stays on the farm's work.

Not yet: photos of bills (coming), spoken replies, morning reminders.

## For developers

`engine/farmstories/talk.py` (the assistant: `records()`, `say()`, `save()`), `speech.py` (Sarvam, Whisper),
`whatsapp.py` (webhook check and signature, Graph API media and replies). Routes: `GET /talk`, `POST /talk` `{text}`,
`POST /talk/voice` (raw audio, its type in Content-Type), `POST /talk/save` `{msg, which?, drop?}`,
`POST /talk/forget`, `POST /talk/settings`, `GET|POST /whatsapp/settings`, `POST /whatsapp/people`, and
`GET|POST /whatsapp/webhook` (Meta's; no pairing code: the verify token and the app secret's signature are the check).
Tests: `engine/tests/test_talk.py`.
