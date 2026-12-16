# Who may see what: owner, manager and worker phones

Farm Stories has no logins. Every phone that syncs is already known to the farm, so the owner says what each one may
see. On the computer: click the farm's name in the sidebar (**Where is my farm**), then **Who may see what**.

| Role | Can do |
|---|---|
| **Owner** | Everything, and sets the others' roles. |
| **Manager** | Everything except changing roles. |
| **Worker** | Records work done, harvests, bills (with their photos), journal notes, to-dos done, map changes, and talks to the farm assistant. Reads the map and plants, weather, the score, to-dos, harvests and water. **Never shown** spending, sales, wages, money cards or charts, and can't use the switches or change settings. |

- The farm's own computers are always the owner's.
- A phone nobody has given a role is an **owner's** at first, so nothing changes until you choose. Once workers have the
  pairing code, set **A phone that hasn't been given a role is: a worker's**, so a new phone sees no money until you
  say so.
- On a worker's phone the Farm screen leaves out Money, Work this month and Switches. The people list comes without
  day wages, and the farm assistant keeps that phone's own conversation and never tells it about money.
- In the journal a worker adds entries, and changes or deletes only their own. The journal's settings and its AI reader
  are the owner's.
- WhatsApp has the same split: each number is a **worker** or **owner or partner** (docs/ASSISTANT.md).

## Workers' entries wait for your OK

Turn on **Workers' entries wait for my OK** under **Who may see what**. From then on a bill, a work day or a harvest
from a worker:

- sent from a worker's phone (with its photo), or a new plant from a worker's phone (with its first photo),
- or drafted by the farm assistant for a worker, in the app or on WhatsApp,

waits at the top of **Home** under **Waiting for your OK** instead of becoming a record.

1. **Approve** makes it a record, photos and all. Like any change, it can be undone.
2. **Send back…** asks what to fix ("it was one day, not two"). At its next sync the worker's phone shows it on
   **Today** under **Sent back by the owner**, with your reason. They tap **Got it** and enter it afresh if it needs
   doing again. **Decline…** discards an entry not wanted at all. Before deciding, **See details** shows all they entered, the photos, and a plant's place on the map.
3. Entries still waiting show on the worker's phone as **Waiting for the owner's OK**.
4. **Decided lately**, under the list, keeps three days of what was approved, sent back or declined. Its photos stay on the
   farm's computer for 60 days after the decision, so **Undo** has them again, and are then deleted.

**From a phone too:** an owner's or manager's paired phone shows the same list from its **Today** page, in Lite and Advanced, with
the details, the photos and a small map. It is read at each sync and can be read without a connection; deciding needs the farm to
answer. Nothing of it reaches a worker's phone.

A worker you trust can be ticked **Trust … : save straight away**; their entries are saved as before. On WhatsApp,
each worker number has its own **trusted** tick. Journal notes, to-dos done and map changes never wait: they don't
touch the farm's money or wages. A manager can approve and send back too. Owners' and managers' own entries never
wait.

**A fence, not a lock.** A worker's phone holds the farm's pairing code. Someone who knows how could send another
phone's id and be taken for it. This keeps money off workers' screens and out of their phones; it isn't protection
against a determined person with the code.

For developers: approvals are `engine/farmstories/approvals.py` (table `held_entries`, settings in farm_meta
`approvals`; `intercept()` holds a worker's `POST /expenses` and `/book/<work_days|harvest_lots|…>` and their
photos, and a worker's new plants from `POST /sync/shapes` with their moments (`/sync/events`, subject_uid = the
plant, kept in the entry's body "moments") and photos (`PUT /sync/media/<uid>.<ext>`), and a worker's change to a plant from `PUT /plants/<uid>` (what `plant_edit`, only
`PLANT_FIELDS`: never its kind's layer or native status; tried and rolled back when it comes, so the entry says what it
was and becomes); `GET /approvals`, `/approvals/mine`, `/approvals/<uid>/photo/<name>` (not for a worker), `POST /approvals/<uid>/approve|send-back|decline|forget`, `/approvals/settings`). On the phone: `mobile/src/lib/approvals.ts`, `lib/ownersOk.ts` and `screens/ApprovalsScreen.tsx`.
Roles: `engine/farmstories/roles.py` (the roles, the worker allow-list, kept in farm_meta `device_roles`);
the gate is `_gate()` in `sync.py`, run on every request after the pairing check.
