# The farm assistant

Say or type what happened, or ask about the farm. The assistant drafts the records for you to check, and answers
from your own records. **Nothing is saved until you press Save.**

- "Paid Ravi and Selvi 600 each for weeding today": two work days with their wages.
- "Bought two bags of neem cake for 900": a bill.
- "Harvested 12 kg of pepper": a harvest.
- "How much did we spend on labour this month?": answered from the records.

![The farm assistant, before it is turned on](../img/assistant.jpg){ .shot }

## Turn it on

<div class="steps" markdown>

1. Open **Farm assistant** in the sidebar.
2. Read what is sent where: what you say, and a summary of the farm's records, go to the AI you choose in
   **Settings › AI** (Claude with your own key, or a model on your own computer). The farm's name and place are never
   sent.
3. Press **Turn on the farm assistant**.
4. Type, or press the microphone and speak. Voice works in English, Kannada, Tamil and more Indian languages, with
   the speech service chosen in the assistant's **Settings**.
5. Check the drafts it shows. Press **Save** to keep them, or **Don't save**.

</div>

## On WhatsApp

The same assistant can answer the farm's WhatsApp number, with text or voice notes, for each person you add. A
worker can tell the farm what happened; only the owner or a partner can ask about money or use the switches. Setting
it up needs a WhatsApp Business number from Meta: the steps are in
[the assistant's notes](https://github.com/hearthewild/farm-stories/blob/main/docs/ASSISTANT.md).

When you save the WhatsApp settings, Farm Stories checks with Meta that the number's messages come to your app (and
links them if not), and says so under **Save**. If Meta refuses an answer, for example because the business isn't
verified yet or a number isn't added as a recipient, it shows under **What went wrong lately** with what to do.

!!! note "Workers' entries can wait for you"
    If you have turned on [approvals](../people/approvals.md), a worker's **Save** sends the entry to you first.
