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
| W-walk | Walk round a plot with (simulated) GPS, Finish, name it, Save with the keyboard open | Its shape and size on the map, sent to the computer | Pass (round 2) |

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
| O7 | Open every page in the sidebar | No error | Pass (fixed: Water; all pages again in round 2) |
| O8 | Double-click Approve | Only that entry is approved, never the one that moves up under the mouse | Pass (fixed, round 2) |
| O9 | Approve, then look for the entry | It is under **Decided lately**; the note names it, and Undo puts it back to waiting | Pass (fixed, round 2) |
| O10 | Approve, send back and decline from the phone | The same as on the computer; a triple tap decides one entry only | Pass (round 3) |
| O11 | Someone decides it on the computer first, then you tap Approve on the phone | Nothing is decided twice; the phone says what was decided | Pass (round 3) |
| O12 | The worker changes a waiting plant just before you tap Approve | Nothing is approved; the new version opens with a note to read it again | Pass (round 3) |
| O13 | Open the waiting entries with no connection | They can be read; the buttons are off, with a note why | Pass (round 3) |
| O14 | A worker's phone | No card, and the page stays empty | Pass (round 3) |
| O15 | Animals: Fed, Count, Record what happened. Compost: Turned, Stirred, Other work | Each is saved under the right animals or batch | Pass (fixed, round 3) |
| O16 | Save a paid work day while a bill in foreign money has no exchange rate yet (no internet) | Saved, and in the books | Pass (fixed, round 4) |
| O17 | A page gets an answer it can't show | Only that page says so, with **Try again**; the menu works | Pass (fixed, round 4) |
| O18 | Open every page while the farm answers slowly, then while it can't answer | Each page says it is still reading, or that it could not; none says there is nothing | Pass (fixed, round 5) |
| O19 | Choose another year, list or kind | The old numbers go at once, never under the new name | Pass (fixed, round 5) |
| O20 | Watch Home while a phone sends an entry | The numbers stay; nothing blinks | Pass (fixed, round 5) |

## Phone-only farmer in India (Lite)

| # | Try | Expect | Result |
|---|---|---|---|
| I1 | Start a farm in Kannada | Every word in Kannada, the passphrase easy to copy onto paper | Pass on the first pages and Money |
| I2 | Spend 1,25,000 | ₹1,25,000 everywhere, right month total | Pass |
| I3 | Harvest, work day and wages in Kannada | Right totals, wages owed shown | Pass |
| I4 | The same in Tamil and Hindi | No English left over | Round 2: every Lite page opened in both, income saved in Tamil. The Sync page too, since round 5. The wording still wants a native speaker |
| I5 | Type Hindi with the phone's own sounding-out keyboard, fast | Every word arrives | Pass (38 keys in 2 seconds, twice) |
| I6 | Close the app with a half-written diary page | It is still there | Pass |
| I7 | Paired: save in airplane mode, look at Sync, then turn the signal on | "1 thing is still only on this phone", then on the farm within about ten seconds | Pass, 4 seconds (fixed, round 3: it said "All sent") |
| I8 | The same with the phone's clock an hour slow, and then an hour and a half fast | Every entry arrives, once | Pass (fixed, round 3) |
| I9 | Lite in Kannada: Today, Settings, the waiting entries | Nothing cut off | Pass (fixed, round 4: the title of Settings). The waiting entries' own lines are still English |

## Farmer outside India (Lite)

| # | Try | Expect | Result |
|---|---|---|---|
| A1 | First start in the United States, then in Germany | USD, then EUR, already chosen; others one tap away | Pass |
| A2 | Type 1.250,50 in Germany | €1,250.50 | Pass |
| A3 | Harvest 120,5 kg; a person paid 95,50 a day | 120.50 kg; €95.50 a day | Pass |
| A4 | Open the map before the farm has a place | The world, not Karnataka | Pass (fixed) |
| A5 | A farm in South Africa | Rand chosen, its place saved as south | Pass. Lite on a phone alone shows no seasons or weather; on a computer **not run** |
| A6 | Type or paste the farm's place as Google Maps, a German or an American writes it | The right place, or a clear "can't read that" | Pass (fixed, round 2) |

## The year's end, another computer, a backup (round 6)

| # | Try | Expect | Result |
|---|---|---|---|
| Y1 | Open the yearly pages on 1 January | The year just finished | Pass (fixed) |
| Y2 | Use the farm on 29 February and 31 December | Every page opens, dates right | Pass |
| Y3 | Pair a phone with a new computer holding the same farm | The diary stays on the phone and goes there | Pass (fixed; automatic test) |
| Y4 | Restore an older backup, then sync | What came after the backup is sent again, once | Pass (fixed; run against a real engine) |
| Y5 | Pair with another farm of the same name | Lite asks; nothing is mixed | Pass (fixed; automatic test) |
| Y6 | Cut the connection at each step of moving the farm | One home, or a plain question | Pass (fixed; automatic test) |
| Y7 | Type half a date, or open another line over a half-written bill | Nothing saved half; the form asks | Pass (fixed) |

## Speed (17 Dec 2026)

| | Case | Result |
|---|---|---|
| Z1 | A farm twenty times the demo farm: open the app, then every page | Home complete in 2 s (was 7); the window never freezes but for 0.1 s at the map's first opening |
| Z2 | The same farm and the same saves on the old and the new engine | Every page gives the same answer |
| Z3 | Phone, Lite: Money, Work, Harvest and a kind of plant, scrolled to the last line | All there; light and dark |
| Z4 | Phone, Lite: add a bill, look at Money | Shown at once, the totals with it |
| Z5 | Print "All time" of Money from the installed computer app | To do: only tried in a browser |

## What we noticed but did not change

Worth doing, roughly in this order:

1. **Correct a line in Lite.** Money, work and harvest can be removed, not changed.
2. **The worker's plant forms in Kannada, Tamil and Hindi.** Advanced is English only.
3. **Pounds and acres** for farms that use them. Weights are in kilograms only.
4. **Numbers in the farmer's own style.** A German farmer types 1.250,50 and reads back 1,250.50.
5. **A bill in foreign money without a rate** counts as 0 in Lite's totals, without saying so.
6. **Weather in Lite.** The farm's place is saved, but a phone without a computer shows no weather.
7. **A worker's jobs on Today.** "Due this week" is far down the Farm page.
8. **A new area or the farm's boundary** drawn by a worker is saved without the owner's OK.
9. A worker who puts an **existing** plant on the map is not held for the owner's OK; only new plants and changes are.
