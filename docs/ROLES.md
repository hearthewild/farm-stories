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
- WhatsApp has the same split: each number is a **worker** or **owner or partner** (docs/ASSISTANT.md).

**A fence, not a lock.** A worker's phone holds the farm's pairing code. Someone who knows how could send another
phone's id and be taken for it. This keeps money off workers' screens and out of their phones; it isn't protection
against a determined person with the code.

For developers: `engine/farmstories/roles.py` (the roles, the worker allow-list, kept in farm_meta `device_roles`);
the gate is `_gate()` in `sync.py`, run on every request after the pairing check.
