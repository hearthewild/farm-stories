# Test cases: using Farm Stories as a farmer would

Run these before a build goes to testers. Use the demo farm or a new, empty one, never a real farm. "Pass" is the
result of the round on 16 December 2026 (phone build 911 on an Android 17 emulator; the computer app in a browser on
the demo farm). **Not run** means exactly that: do it on a real phone.

## Who we test as

| Who | Phone and place | What they need |
|---|---|---|
| Smallholder in Karnataka | One Android phone, Kannada, Lite, no computer | Money, wages and harvests in rupees, read at a glance |
| Farm worker | Their own Android phone, Advanced, paired as a worker, poor signal | To plant and log quickly and lose nothing |
| Farm owner | A computer at home and a phone | To see what workers sent, and correct it |
| Grower in Germany | Phone, euros, decimal comma, metres | The same app with nothing Indian assumed |
| Rancher in the United States | Phone, dollars, feet | Feet everywhere, dollars from the first screen |

## Worker in the field

| # | Try | Expect | Result |
|---|---|---|---|
| W1 | Plant something in airplane mode | "Saved on this phone", and Today says 1 still only on this phone | Pass |
| W2 | Turn the signal back on and do nothing | It is sent within about half a minute | Pass |
| W3 | Fill half the plant form, then have Android close the app | The form comes back with what was typed | Pass |
| W4 | Press Back with something typed | Asked before it is thrown away | Pass (fixed: harvest crop, new person) |
| W5 | Type a number and tap Save once, keyboard still open | It saves on the first tap | Pass (fixed) |
| W6 | Measure a plant's height, typing the distance | The box and **Next** stay above the keyboard | Pass (fixed) |
| W7 | Look at Today after a month of planting | Today's plants first; 7 days, 30 days and all one tap away | Pass with one plant; not run with a month's |
| W8 | Type a harvest of 3,5 kg | Saved as 3.5 kg | Pass |
| W9 | Write a journal page while a sync runs | The cursor and the words stay | Pass |
| W10 | Walk a boundary; photograph with the camera; measure a real tree | Right shape, photo kept, height within about 10% | **Not run**: needs a real phone outside |

## Owner at the computer

| # | Try | Expect | Result |
|---|---|---|---|
| O1 | A worker's plant waits | All details, the photo, and its place on the map before deciding | Pass (new) |
| O2 | A worker moved a plant | Old and new place on one map | Pass (new) |
| O2b | Decline an entry entered twice | It is gone, never saved; the worker's phone says it was declined | Pass (new) |
| O3 | Type in a form while the farm syncs | Nothing typed is lost | Pass (fixed) |
| O4 | Change a plant on the map, then Undo | It goes back | Pass (fixed) |
| O5 | Choose feet in Settings | Every height, distance and tank level in feet | Pass (fixed on six pages) |
| O6 | The farm's engine stops for a moment | The farm stays on the screen with a note | Pass (fixed) |
| O7 | Open every page in the sidebar | No error | Pass (fixed: Water) |

## Phone-only farmer in India (Lite)

| # | Try | Expect | Result |
|---|---|---|---|
| I1 | Start a farm in Kannada | Every word in Kannada, the passphrase easy to copy onto paper | Pass on the first pages and Money |
| I2 | Spend 1,25,000 | ₹1,25,000 everywhere, right month total | Pass |
| I3 | Harvest, work day and wages in Kannada | Right totals, wages owed shown | Pass |
| I4 | The same in Tamil and Hindi | No English left over | **Not run**; wants a native speaker |

## Farmer outside India (Lite)

| # | Try | Expect | Result |
|---|---|---|---|
| A1 | First start in the United States, then in Germany | USD, then EUR, already chosen; others one tap away | Pass |
| A2 | Type 1.250,50 in Germany | €1,250.50 | Pass |
| A3 | Harvest 120,5 kg; a person paid 95,50 a day | 120.50 kg; €95.50 a day | Pass |
| A4 | Open the map before the farm has a place | The world, not Karnataka | Pass (fixed) |
| A5 | A farm south of the equator | Seasons the right way round | **Not run** |

## What we noticed but did not change

Worth doing, roughly in this order:

1. **Approve from the phone.** An owner away from the computer can't say yes to a worker's entry.
2. **Correct a line in Lite.** Money, work and harvest can be removed, not changed.
3. **The worker's plant forms in Kannada, Tamil and Hindi.** Advanced is English only.
4. **Pounds and acres** for farms that use them. Weights are in kilograms only.
5. **Numbers in the farmer's own style.** A German farmer types 1.250,50 and reads back 1,250.50.
6. **Dates** still shown as 2026-12-13 on Certifications, My farm, Switches and Budget.
7. A worker who puts an **existing** plant on the map is not held for the owner's OK; only new plants and changes are.
