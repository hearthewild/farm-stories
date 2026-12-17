# What changed

## Next

## 0.9.11 (beta)

- **Faster**, above all on a farm with many plants, bills and birds. On a made-up farm twenty times the demo farm:
  - Computer: opening the app took 7 seconds before Home was complete and now takes 2. Certifications went from 9 seconds to under half a second; stock, animals, machines and budget from 2 seconds to under half a second.
  - Computer: the window no longer freezes for a moment at each click, while typing in a search, or when the farm has news. The map stays ready between pages, at the place you left it.
  - Computer: saving takes a fraction of the time, and no save waits for the work the farm does in the background.
  - Sync over the internet, and a computer's first copy of a farm on a server, send about a fifth to a seventh as much.
  - Phone: looking for what still has to be sent, opening a plant's story and the totals of Money, Work and Harvest are many times quicker. Long lists show at once and go on as you scroll. A sync with nothing new no longer redraws every page or makes another backup, which spares the battery.
- **Animals and Compost** save again: **Fed**, **Count** and **Record what happened** for animals, and **Turned**, **Stirred**, **Used on a block** and **Other work** for a batch, were refused ("group uid is needed"). No version until now could save them on the computer.
- Phone: **Say it** in English works when the phone has another kind of English than the one asked for. It said "This phone can't hear this language yet".
- Phone: **approve workers' entries from your own phone**, in Lite and Advanced. When entries wait for your OK, Today says how many. Open one to see everything the worker entered, the photos, and for a plant a small map of where it stands; then Approve, Send back with a reason, or Decline. Without a connection you can read them and decide later. Owners' and managers' phones only; the farm's computer needs 0.9.10 or newer for Decline and the details.
- Pages that say something only once they know it. While a page was still reading, or when the farm didn't answer, many pages spoke as if there was nothing:
  - Computer: Home said "Nothing recorded" and "The first page is empty", Nature "Nothing recorded yet", the papers "Nothing waiting", the planner "Nothing due today". They now say they are still looking, or that it could not be read. What is already on the page stays when a later look fails.
  - Computer: Home's numbers no longer vanish for a moment when a change arrives from a phone.
  - Computer: after another year, list, kind or day is chosen, the earlier one's numbers are no longer shown under the new name while the new ones are read. This holds for harvests, work, money, budget, watering, nature, the planner, the journal and the reports.
  - Computer: in a narrow window, the "spent / sold" key on Money and bills no longer lies over the menu.
  - Computer: a save or a sync that ends after another list, day or range was opened no longer brings the earlier one back.
  - Computer: contour lines and satellite or drone pictures that could not be read are asked for again by themselves.
  - Phone: the **Sync** page and the header's sync words are in Kannada, Tamil and Hindi too. They were English only.
  - Phone: when the computer can't be reached, the Sync page says so in plain words. It showed a technical message ("java.net.ConnectException").
  - Phone: Farm, Map, Where is my farm, the diary and the approvals say when something is still on its way or could not be asked for. "Up to date" is said only after a recent sync.
- A sixth round: the turn of the year, moving the farm between computers, backups, and answers lost on the way:
  - In January the yearly pages (nature's invoice, the inspection papers, the plants report, My farm, Water) open on the year that just ended. They opened on an empty new year.
  - Joined blocks: work, harvests, soil tests and bills filed under a block that was later joined to another show under the new one.
  - Computer: a form open in a list keeps its photo and notes for the record they were chosen for; another record no longer gets them. Money and bills asks **Save it** or **Don't save** when another line is opened over a half-written one.
  - Computer: a date typed in the planner or on an inspection is saved once it is complete, not at every key.
  - Computer: when another farm is opened, nothing of the one before stays on the map or in a half-written form, and its late answers are dropped.
  - Plants report: says how much of the harvest came from plants that aren't named in it.
  - Moving the farm to a server or back: a connection lost at any point of the move no longer leaves two homes, or none. My farm says when it isn't sure the farm arrived, with **Send it again** and **The server is gone: keep the farm here…**. Changes made offline keep the day they were made. The vault is set up only while the farm answers, so two computers can't each make one.
  - Phone: the diary stays on the phone when it is paired with a new computer, or the farm came back from an older backup, and is sent there. It was deleted from the phone. After a restore, notes, photos, plants and records newer than the backup are sent again.
  - Phone: a farm is known by a mark of its own, not only its name: two farms with one name are no longer mixed. The computer needs this version too.
  - Phone, Lite: with a farm on the phone and another on the computer, the diary waits for your choice like everything else, and stays when you keep them apart.
  - Phone: one diary page the computer refuses no longer stops the whole sync.
  - Phone: a page deleted on the computer while you were changing it on the phone is kept as a new page.
  - Phone, Lite: a backup of another farm, opened on a paired phone, asks before it joins the computer's farm.
  - Phone, Lite: on a worker's phone, or with an old version on the computer, Today says that money, work and harvests made on the phone stay there, and how many. The Sync page said all was sent.
  - Pairing: the code is accepted without its dashes, or with spaces. It was refused as wrong.
  - Phone, Lite: in a new month, Money, Work and Today move on to it by themselves. A task ticked offline counts on the day it was ticked.
- A fourth round, with many phones and computers working on one farm at once, odd input sent to every address, power cuts and old versions:
  - Work: a work day with a wage could not be saved while the books held a bill in foreign money that still had no exchange rate (with no internet, or a currency the bank doesn't publish).
  - Computer: a page that goes wrong says so in its own place. It left the whole window empty, menu and all.
  - Computer and phone: a fault in the farm's engine is now told at once. The connection was dropped before, which looked like "the farm can't be reached", and the entry was sent again and again with everything behind it waiting.
  - Sensors: a loose wire that sends "nan" is no reading. Numbers that are no numbers are never kept, and one kept earlier no longer stops a page from opening.
  - Phone: a record changed twice on the computer within the same second could stay at its first version on the phone. Phones that have such a record get it right at the first sync after the update.
  - Phone: the title of Settings was cut at its last letter in Kannada.
- A third round of looking for faults, page by page and form by form, on the computer, the phone, the sync and the farm's records:
  - Money: a bill made by another register (a work day, a machine, an animal bought) keeps its amount and day in step with that register, and says where to change it. Cents are kept exactly. Changing a bill's currency asks for the new rate. A bill saved when its photo fails to save is no longer added twice.
  - Money: a new farm outside India counts in its own country's currency from the start, and more currencies are in the list. Nature's invoice no longer fills in India's prices (in rupees) for a farm that uses other money: it asks for yours, and counts nothing until it has them.
  - Work: a wage typed by hand stays when another detail of the day is changed. Days and hours no longer contradict each other. Pay for a day on several areas is shared between them.
  - Budget and profit: taxes are counted in the budget, and the wear of a machine is no longer counted twice in a year it was bought or sold.
  - Tasks: "every 31st" stays on the last day of each month, month and day names are only read as whole words, and "today" is the farm's own day, even when the computer is in another time zone.
  - Harvests: ripening seasons and reasons that hold only for India's side of the world are not shown for farms south of the equator.
  - Forms: a list that must be chosen starts at **Choose…**, not at its first line. Anything that can't be saved or deleted says so and why; a few failed without a word.
  - Map: **Undo** and **Redo** put back exactly what each save changed, however often they are pressed. Areas with a hole or in several pieces are shown and measured right; reshaping or splitting them is refused (do it in QGIS), as it would lose the hole. Joining areas keeps everything filed under them. A double click can't save a shape twice.
  - Plants: a row counts each of its plants on the map, the latest health shows whichever form saved it, and a corrected day of death counts in the Survival report. A farm in several parcels has their sizes added up. Deleting a plant put out from the nursery gives it back to its batch.
  - Merging two kinds of plant keeps a threatened kind private.
  - Switches: a switch that should be off is asked again until it says so itself, with a note on the page meanwhile. The end of a run is written down before the switch is told, so a lost answer can't leave a pump on. Switching on again keeps the later end. Disconnecting a switch turns it off first. A new or changed schedule starts at its next time, not at once; a start that gets no answer is tried again for two hours; and a schedule "as the plan says" gives the share for its own days.
  - Switches: a device that names its own MQTT topics (Zigbee2MQTT and others) was found but its state never heard. A board that says it is offline, or a sensor silent for a day, shows as not answering instead of its last value.
  - Water, soil and weather: the last reading of a day counts for that day, not the next. An old forecast is not used for days that have passed. An empty pond no longer loses water to the sun. N, P and K are kept in the unit the lab gave.
  - Season pages: farms south of the equator see when their rains start (from October) and a season that runs over the new year.
  - Nature: a bird heard by your own BirdNET recorder is named in reports, the farm's story and the day's page only after its status is checked; until then only the farm's own screens name it. A threatened kind is kept without its name everywhere, also in the inspector's diary ("[protected plant]"), photo captions and the checklist.
  - Papers and certificates: a paper read again keeps what was already checked and filed. A date that doesn't exist, misread from a paper, no longer stops the page. Marking a certification step keeps its notes. The app's own finished to-dos ("Stop burning…") no longer count as faults in the inspection check.
  - Talk and the assistant: **Save** on an older message saves that message's drafts, also after a long talk was cut or an answer came in meanwhile.
  - Phone, Lite: an earlier farm's backup found on the phone is kept under its own name and can be opened from Settings. The first automatic backup wrote over it. A backup folder that holds another phone's copy keeps it too.
  - Phone, Lite: numbers said in Kannada, Tamil and Hindi are understood in their joined and short forms, dates and prices per kilo are not taken as money, and a box stays empty when the phone isn't sure. Two people or crops with similar names are no longer mixed up.
  - Phone: the pay shown for a work day is the wage agreed on that day, and a day saved without pay stays so. 1.250 in a money box is 1250. A bill in another currency shows its own sign. An emptied day wage is taken away.
  - Phone: in India, entries made before 5:30 in the morning were counted on the day before. Weather older than two hours is no longer shown as "now", and the 30 days' rain is this year's. Journal photos on an iPhone no longer vanish after an update. A note, height and photo added while putting a plant on the map go into its story.
  - Sync: a phone whose clock is wrong, even by a few minutes, no longer leaves some of its entries behind: each change is marked when it is made and sent until the farm has it. The first sync after this update sends everything once, so it takes longer. A large farm goes in small pieces and carries on after a lost signal.
  - Phone: after its clock was put right (put back), a phone could wait for hours before it synced or made its automatic backup. It now does both at once.
  - Phone, Lite: an entry goes to the computer within about ten seconds (it could take two minutes), and until then the phone says it is **waiting**. It said "All sent" while the entry was still only on the phone.
  - Phone, Lite in Tamil: the day someone last worked was cut off under their name.
  - Sync: a change made on a computer could disappear from its screen for a minute when the farm lives on a server. Moving the farm from a server brings along what waits for your OK and late entries from phones, and keeps the list of changes the farm refused.
  - Backups: a farm restored from a backup made on a server takes changes again (it refused every save), says that the farm may still be in use there, and phones send it again what the backup was too old for.
  - Workers: a worker's phone changes and deletes only the worker's own journal entries. **Undo** of a decision has the entry's photo again; photos of decided entries are kept for 60 days, then deleted.
  - Reports: choosing a report, or **+ New report**, brings it into view. It opened below the window, so nothing seemed to happen.
  - Units: the weather on My farm, Nature, Solar power, Reports and in the journal's farm days follows Settings › Units; they always said °C, mm and km/h. Dates are written out on Certifications, My farm, Switches and Budget.

## 0.9.10 (beta)

- **Waiting for your OK** has **See details**: everything the worker entered, the photo, and for a plant its place on the farm's map with what grows near it. A moved plant shows the old place and the new one.
- **Decline…** beside Approve and Send back discards an entry you don't want, with its photos. The worker's phone says it was declined.
- **Waiting for your OK** keeps **Decided lately**: what you approved, sent back or declined in the last three days, and when. An approved entry used to vanish without a word. The **Undo** note now says what was approved, and a double click can no longer approve the next entry in the list.
- Phone: a farm's GPS point is read the way people copy and type it: from Google Maps (12°58'12"N 77°35'24"E), with S or W, with a decimal comma, or as a map link. Some of these gave a place in the sea, with no warning. If your farm's place was typed on a phone, look at it once in Settings.
- Lite: **Where is your farm?** says what the place is used for: the map of your plants, and the weather and season advice once a computer is paired. It promised weather on a phone alone, which has none yet. Every page has a button to start the farm, and the backup reminder waits until something is written.
- Phone: in Tamil the diary's tab is no longer cut off, long button words are centred, the harvest bars on the Farm page are drawn right, and a plant with a change that waits no longer says it is up to date as well.
- A round of testing as farmers and workers use the apps ([docs/TEST-CASES.md](docs/TEST-CASES.md)), and the fixes it led to:
  - Phone: the first tap on **Save** with the keyboard open only closed the keyboard. It now saves. **Save** and **Cancel** stay in view at the foot of every long form.
  - Phone: **Measure it** asks how far you are first, so the keyboard no longer hides the box.
  - Phone, Today: **Added from this phone** shows today, 7 days, 30 days or all, with the number of each; tap a plant to open it. It counts by the day a plant was added, not the day it was planted.
  - Phone, Today: "0 all sent to the computer" now reads **All sent**, or how many entries are still only on this phone.
  - Phone: a form asks before it throws away what was typed, and a plant or journal page half written comes back if Android closes the app. Today's numbers change as soon as something is saved, and a sync that failed tries again by itself.
  - Phone: decimals typed with a comma (3,5 kg) are read right everywhere. Amounts keep the farm's own grouping.
  - Lite: a farm outside India counts money in its own currency, chosen when the farm is started or in Settings, and its map opens on the world, not on Karnataka.
  - Phone: one page with a fault shows a message and **Try again**; it no longer closes the whole app.
  - Computer: plant heights, distances and tank levels follow feet or metres on every page; **Find a plant** and the change form take spaces; what you are typing is kept when the farm syncs; the map's **Undo** covers changes to plants; the Water page no longer fails when the farm connects.
  - Computer: if the farm can't be reached for a moment, the farm stays on the screen with a note.
- Computer app: right-click a photo, a bill or a video for **Copy picture** and **Save to Downloads**. The window's own Copy Image and Download Image did nothing. Saving a Word, Excel or other paper from Farm papers goes to Downloads the same way, with a button that shows the file.
- Phone: a plant you add stays on the phone's map after it is sent, until the owner's OK. It is a white dot with an orange ring; a plant whose change waits keeps its colour and gets the same ring. **Waiting** in the key shows only these. Before, a worker's new plant went from their map once it was sent.
- Phone: a plant in the wrong place can be moved. On its page, **Wrong place? Move it on the map**, then tap where it stands, or **Use where I stand**. A worker's move waits for the owner's OK like any change ("place moved 12 m north"); a new plant that still waits just gets its new place. The farm's computer or server needs this version too.
- Dead and removed plants are hidden on the map. **Died (stumps)** on the computer, or **Dead or gone** under ☰ on the phone, shows them. A plant opened from the search still shows.
- A plant whose planted day is put right (an old nursery bill turns up) shows that day in its story too. The story kept the old one.
- **Money and bills** has a search: a shop, what was bought, a bill number, a note or an amount, in every year, with the total of what it finds.
- **Money and bills**: click any box, month or kind of cost to see only its lines and their total. Before, only three boxes did this.
- Computer app: **Find a plant** finds plants that died or were taken out too, after the living ones, and says so ("Breadfruit #1 · died 2024"). It listed only living plants. The map panel's search does the same, and says when nothing matches. The map's scale bar follows Settings › Units.
- Lengths and heights in **feet**: the phone has the choice under Settings, for tree heights (shown, typed and measured with the camera), distances, GPS accuracy and the map's scale. A phone starts with what the farm's computer uses (Settings › Units there) and can choose its own. The records stay in metres.
- Computer map: an approved plant shows at once, and a kind the farm gets after you ticked only some kinds is shown instead of staying hidden. A line above the list says when only some kinds are ticked.

## 0.9.9 (beta)

- Phone: a plant's page has **Change its details** (what it is, its name, variety, how many, planted on, came from, how it is doing, a note). It works with no signal and goes at the next sync; a worker's change waits for the owner's OK, showing what it was and what it becomes.
- Phone: the ring and "Read its story" on the map follow the plant you tap, and a tap on open ground takes them away. A plant once shown on the map stayed ringed whatever was tapped next.
- Phone: **Back** returns to where you were. From **Log something** or **On the map** it goes back to the plant's page (a note you began is kept in Log), and between tabs it goes to the one you came from; it always went to Today. **Cancel** in Log returns to the plant again, and opening a plant from the map's search closes the keyboard.
- Recent changes says "Sent for the OK: …" for a worker's entry that waits.
- The website and the guide link to Farm Stories on YouTube, Instagram and Facebook.
- The computer now shows what a phone synced, what another computer changed and what waits for your OK without restarting the app: it looks every 15 seconds and when its window comes to the front (only people's changes count, not the weather or sensors). A page you are using is left as it is, with a **The farm has news · Show** button; before, **Arrange** on Home could close by itself.
- New plants from a worker's phone now wait for the owner's OK, with their photo, like bills, work days and harvests. Approved, the plant is on the map with its photo; sent back, the worker's phone says why.
- A plant typed as "Himalaya Mulberry" on the phone was saved as Ber, because "mulberry" ends in "ber". A kind typed on the phone or the computer is now that kind, and the farm assistant's looser matching takes whole words only.
- Recent changes says what was done ("Added plant “Ber #3”", not "Added map point and 2 more changes") and which phone or computer did it, shows one device's changes with **Made on**, and a click opens the plant on the map, the shape, or the page of a bill or harvest.
- "Find a plant" in the sidebar lists the plants as you type a part of the name, kind or number (it used to need the whole name).
- The map's **By kind** list: a ticked kind is a kind shown, with **all · none** (before, "show all" unticked every box and hid itself).
- The plants report: **‹ Every kind** on the report goes back, choosing a kind scrolls back up to the choices, and the tables' headings wrap so no column is cut off.
- Phone: if Android closes the app while the camera is open, the plant form comes back with what was typed and the photo just taken.

- The guide: Lite has its own tab (Lite, on your phone) with five short pages — start here, money/work/harvests, plants and the map (with pictures), diary and backups, and with a computer — in all four languages. Advanced has its own tab, so a Lite reader's menu no longer leads into the computer's pages.

- Lite in Kannada, Tamil and Hindi: Settings, the Diary (its calendar too) and the month names on Money and Work are now in the phone's language. Found while recording the promo video.
- Lite in Kannada, Tamil and Hindi, the rest: the Diary's writing page (its buttons, starting pages and questions) and the page that reads an entry, the GPS messages ("Location is off", "Looking for satellites…"), the photo messages, and Settings' Look and About parts. Screen readers hear the calendar's buttons in the phone's language too.
- Diary: today's date no longer disappears from the calendar once you have written that day; the tool row (Photo, Gallery…) keeps its own height; Kannada, Tamil and Hindi letters are no longer pulled apart by wide spacing.

## 0.9.8 (beta)

- Lite: a phone with its own farm that pairs with a computer keeping another now asks first: use the computer's farm (yours is kept on the phone), add yours to it, or keep them apart. Nothing is merged without asking.
- Desktop 3D map: plants hidden behind another tree no longer put their names on it.
- Desktop map: zoom in and every plant shows its name, or its kind and number (Mango #3), in 2D and 3D; **Names** turns them off.
- Lite: Money, Work and Harvest can show any two dates (Dates › From, To), and 📊 Excel shares just those days.
- Lite gets the full phone map: walk or tap your farm's boundary, plots, fences and pipes, save tanks and gates where you stand, search, and choose what shows. Lite and Advanced now share one map.
- Map: tap kinds in the key (Trees, Climbers…) to see only those, one or several; Done sits at the top of “Show on the map”.
- Lite: a phone paired with a computer takes the farm's place from it, so Today no longer asks "Where is your farm?" when the computer already knows.

- **Lite: a map of the plants.** On **Plants**, tap **Map**: each plant on the farm's map with its name (and how
  many), the plots, pipes, tanks and valves drawn on the computer, a key, and **☰** to choose what shows. Tap a plant
  to open it. The phone only looks at the computer's lines and points; it never sends them back.
- **Lite: by year, any year.** Money, Work and Harvest have **Month**, **Year** and **All time**; tap the year to pick
  any year, and a year lists each month (tap one to open it).
- **Lite: Excel.** **📊 Excel** on Money, Work, Harvest and Plants shares the time shown as one .xlsx file, a sheet
  each for money, work, harvests and plants, headings in the phone's language. Opens in Excel and Google Sheets.
- **Lite: saving a plant's spot.** The button is now **📍 Save this spot**; the keyboard closes and a box says
  "Taking your location…" with the seconds and a Cancel. Lite's forms now scroll above the keyboard, so the spot
  button and Save are no longer hidden under it.
- **Plants in Lite.** A new **Plants** tab, and **+ Plant** on Today: what was planted, how many (one tree or a
  group like 200 coffee), the day, the plot, and if wanted the spot where you stand. Open a plant to add a note, or
  say it died or was taken out, and why. A phone that syncs with a computer shares its plants both ways: the
  computer's plants show in Lite, and the phone's show on the computer's map. Asked for in beta testing.
- **Lite on a worker's phone says so.** A phone the farm's computer treats as a worker's is never sent money, wages
  or harvests, so Lite had nothing to show and offered to start a new farm. It now says "This is a worker's phone"
  and how the owner changes it (Where is my farm › Who may see what). Found in beta testing.
- **Syncing ends with "Sync completed" and a Done button** that goes back to writing. The first page's computer
  button now reads **Sync Farm Stories from computer**.
- **The phone's sync pill speaks the app's language** ("1m ago", "Pair", "Syncing…" and what a screen reader
  says about it), and so does the Settings button.
- **A worker's phone leaves out the diary and the week's logging** on Today, which workers don't need.
- **The phone's map colours plants by form and points by kind, with a key.** Trees, palms, shrubs, climbers and
  herbs each have a colour, gone plants are grey, and valves, tanks, sensors and the rest have their own; before,
  every point that wasn't a plant was the same blue and looked like a kind of tree.
- **The backup passphrase copies in one go.** It was five pieces, so a long press took only one group; it is one
  piece now, and a **Copy or share** button sends it to a password manager, notes or the clipboard.
- **Saving the farm's place says so.** On Today the card went away with no word; now a message shows the place
  saved and what it is used for.
- **The website's download cards have the platform icons** (Mac, Windows, Linux, Android).
- **Farm Stories is in the Microsoft Store.** On Windows it installs with no warning and updates itself; the
  website, README, install guide and the user guide now send Windows users there first.
- **Simple mode is now called Lite.** Same mode, a clearer name, in all four languages.
- **The website in English, ಕನ್ನಡ, தமிழ் and हिन्दी**, both Lite and Advanced, with Lite shown first and free for
  every farmer.
- **The guide in English, ಕನ್ನಡ, தமிழ் and हिन्दी**: every page, with a language switch. A page whose English
  changes later says so until its translation catches up.

## 0.9.7 (beta)

- **Simple mode: the farm on the phone, for the small farmer.** In English, Kannada, Tamil and Hindi, on Android and
  iPhone, with no internet, no account and nothing to pay: money in and out, workers' days and what each is owed (with
  **Pay**), harvests and sales, the diary, and a free 🎙️ on every form that fills it from what you say. The phone keeps
  the same farm file as the computer, with the same rules, and its sums are checked against the computer's on a shared
  test farm. **Backups only you can open**, sent through the phone's share menu to Google Drive, WhatsApp or Files,
  with a passphrase to write down. **A PGS-India record** as a PDF. **Advanced** (the map, plants, water, sensors)
  needs a computer; with one paired, money, work and harvests go both ways, and the phone carries on with all of them
  if the computer is put away. docs/SIMPLE.md; translators: docs/TRANSLATING.md.

- **The website shows Simple mode first**, for farmers with a phone and a small farm, with Advanced (the computer)
  in its own tab. The README and the guide start with Simple too.
- **Microsoft Store package:** no longer asks for a restricted capability the Store refused; nothing changes for the
  farm file or backups.

- **Automatic backups on the phone.** On by itself, off in Settings: once a day the farm is sealed with your passphrase
  and your phone's own backup copies it (Google on Android, iCloud on an iPhone); a new phone with the same account
  offers to open it. Android can also keep a copy with photos in a folder you choose. **Back up now, with photos**
  still sends one anywhere. Settings also shows and changes **the farm's place**.

- **"Where is the farm?" comes first.** The weather, the rain record, the sightings nearby and the season advice all
  start from the farm's place, so until it is saved the phone's Today asks for it (stand on the farm and tap, or type a
  GPS point) and the computer's Home asks too (paste a point or a map link, or confirm the map's middle).

- **WhatsApp setup checks itself.** Saving the token (or turning on answering) links the WhatsApp account to your Meta
  app if Meta left it out, and says so under Save. When Meta refuses an answer (an unverified business, a number not
  added as a recipient, an expired token) or the farm can't answer a message, WhatsApp's settings show it under
  **What went wrong lately**, with what to do. Before, both were invisible.
- Privacy policy: lists the farm assistant's services (Claude, Sarvam, Meta for WhatsApp). WhatsApp setup steps rewritten
  from a real run through Meta's current dashboard, including publishing the Meta app.

**For developers: the engine's routes are in modules by part of the farm.** sync.py, the engine's web server, had
grown past 2,600 lines with about 160 routes in it. Now it checks each request and hands it to one of fourteen route
modules (tasks, journal, water, money, certification, map, papers, backups, AI, plans, registers, plants, nature,
weather); nothing the apps see changes. docs/DEVELOPING.md, "Routes", says where each group lives and how to add one
(#40).

- The website has a menu on phones too (a row you can swipe), with **How to use it** first.
- **A user guide with a picture for every step:** <https://hearthewild.github.io/farm-stories/guide/>. Installing,
  a first look round, the phone, Home and your dashboard, the journal, the farm assistant, the planner, the map, water
  and weather, nature, harvests, work and wages, money, reports, who may see what, and approving workers' entries.
  The pictures come from the demo farm and are retaken before each release (guide/README.md).
- **Workers' entries can wait for your OK.** Turn it on under Who may see what: bills, work days and harvests from a
  worker's phone, the farm assistant or WhatsApp wait on Home until you approve them, or you send them back with a
  reason that the worker's phone shows on Today. Trusted workers' entries are saved straight away (docs/ROLES.md).
- This computer shows once in the device list, under its own name.

**Fixed:** naming a phone in Where is my farm did nothing in the desktop app. Android phones now show their maker
with their model code ("OnePlus CPH2649").

**Who may see what (new).** Each phone is an owner's, a manager's or a worker's, set on the computer in Where is my
farm. A worker's phone records work, harvests, bills and the journal, but is never shown the farm's money, wages or
switches. No logins. See docs/ROLES.md.

**A dashboard you arrange (new).** Home is now cards you can move, widen, hide and add to: a chart, a number, a
table, a gauge or a note from any number the farm keeps (weather, rain, money by category, wages, harvests, water,
tanks, soil, compost, birds, solar, any linked sensor), over any stretch of time. The farm's layout is shared by every
device; a computer can keep its own, and so can a phone (arranged on the phone: move cards up or down, hide them).
Every change can be undone. See docs/DASHBOARD.md.

**Reports you build (new).** On Reports, make your own from headings, your words, any chart, number or table, and
whole built-in reports, over any stretch of time, or start from a built-in one with "Copy and change". Printed like the
others and kept in the farm for every computer.

**The phones' Farm screen, arranged on the computer (new).** Choose its cards and their order in Arrange, including
charts and numbers of your own; the phone reads them at each sync and shows them in the field.

**Moving cards by dragging works in the desktop app.** Drag a card by its ⠿ grip; dragging tasks in the Planner and
dropping photos into the Journal now reach the page in the desktop app too.

**Pages no longer stay empty when the app opens while the farm is starting.** A read that can't reach the farm is
asked again for a few seconds instead of giving up.

**About this farm (new).** A short write-up at the top of the dashboard and on the phone's Farm screen, written on
the card or in Settings › Your farm, shown or hidden as you like.

**Pictures for every wild kind in the demo farm.** Openly licensed iNaturalist photos, with their credits. A bird only
heard now borrows a photo of the same kind taken on the farm.

## 0.9.6 (beta)

**Switches without Home Assistant, and sensors that steer the watering (new).** The farm can talk straight to
ESPHome and Tasmota relay and sensor boards through an MQTT broker; they show up by themselves. A wet soil probe in
a zone skips its watering; a motor that fills a tank may run with the valves closed and stops when the tank is full;
the Switches page warns when a tank is low or full; linked sensors' readings are kept every 5 minutes. The guide has
an ESPHome example (relays off after a power cut, an off-timer on the board) and wiring safety.

**Water by the plan, and watering schedules (new).** The Switches page works out how long to open each drip zone
for the young plants in it, with a Water now button (and "As planned" on the phone), and says to skip after rain.
Schedules start valves, the motor or a light at a time each day or every few days, valves first, not after rain,
and never hours late after a power cut.

**The demo farm shows more (new).** Pretend switches: open a drip valve or run the well pump from the desktop or the
phone and watch the header tank and the soil moisture move, with the same safety rules and log as real switches, and
nothing real switched. Also a solar inverter running the pump, organic (PGS-India) and Bird Friendly certification
goals, map history, and satellite pictures of the land since 2016 that show without going online.

**Land in acres, roods and perches (new).** Settings › Units › Land has "acres, roods and perches" (4 roods, 160
perches to the acre), as in Sri Lanka and older records: "2 acres 1 rood 10 perches". (#3)

**Fixed: land rates always said ₹.** The land rate, its chart and "Add this rate" now show the farm's own currency
(Settings › Money). (#2)

**Fixed: the Switches page was squeezed into a column one word wide.** Its page style shared a name with the map
legend's colour swatches.

**Talk a plan over with the planner (new).** A plan has a **💬 Talk it over** tab: ask why ("why these trees?") or
ask for a change ("move the fruit trees closer to the house", "fewer plants that need watering"). The planner that
drafted it answers; a change redraws the lines still to decide and the plan's overview, years and months, while lines
already added stay on the farm. **Undo that change** goes one step back. The talk is kept with the plan.

**Plan prints with close-ups (new).** Printing a plan now pictures the map sharp and page-shaped: the whole plan with
numbered boxes, then a full page for each box, close up (about 140 m across), with the lines that have spots in it.
Every number can be read in the field.

**Farm assistant (new).** Say or type what happened ("paid Ravi and Selvi 600 each for weeding today, bought neem cake
for 900") or ask ("how much did we spend on labour this month?"). It answers from the farm's records and drafts the
entries (work and wages, expenses and sales, harvests, notes, to-dos done, switches) to check and **Save**; nothing is
saved before that. Voice notes in English, Tamil, Kannada and other Indian languages are heard by Sarvam with your own
key, or by Whisper on the computer. On the desktop (Farm › Farm assistant) and on the phone (Farm screen). Off until
you turn it on. docs/ASSISTANT.md

**The farm assistant on WhatsApp (new).** With your own Meta app and a number for the farm, the people you add can
message or send voice notes to the farm on WhatsApp and get the same answers, with Save and Don't save buttons.
Workers can tell the farm what happened; only owners and partners see money and can switch things. docs/ASSISTANT.md

**Switches (new).** Valves, motors and lights on the farm, switched from the desktop and the phone through Home
Assistant. Link a place on the map to a Home Assistant switch; a valve or motor is only ever switched on for a number
of minutes, the motor won't start with every valve closed, closing the last valve stops the motor first, and a
valve's run goes into the watering register. docs/SWITCHES.md

**Computer models: delete and update.** Settings › AI lists every model installed on the computer, with its size and
whether it's in use. **Delete…** removes one after asking. Once a day Farm Stories asks Ollama's library whether a
newer version is out (a few hundred bytes); if so, an **Update** button appears. **Update models by themselves** is
there too, off unless you turn it on, since an update can be several GB.

**Sketch: turn, size and move it by hand.** Besides the two-point placing, a sketch can now be turned (a slider and
1° or 5° steps), made bigger or smaller, and dragged into place, before or after the two points.

**Settings › AI at a glance.** A "who does what" table lists every part of the app that can use AI (journal,
Planner's helper, Plan my farm, farm story, certification ideas, reading papers) and the AI it uses now, under one
default for the farm and what to do when Claude can't be reached. The offline models are here too: which are
installed, which this computer can run, and a download button. A Claude sign-in made with `ant auth login` now shows
as the key in use instead of "No key yet".

**Plan my farm, tidier.** The overview's notes have icons and sit in two columns; the map is as tall as the window
and stays beside you as you scroll. Click a line in What to plant to keep it picked: its spots stay lit and the map
moves to them (click again or press Esc to let go).

**Talk about your farm in Claude Desktop, with your own Claude account.** Settings › AI › **Use Claude Desktop
instead** shows the lines to paste into Claude Desktop's config (with a Copy button and where the file is on a Mac
and on Windows). Claude can then look at the farm in metres, what grows by layer, the usual weather, your open tasks
and recent journal notes, never the farm's map position, name, land records or threatened plants. It can save a plan
as a draft in Plan my farm; nothing is planted or added to the Planner until you accept lines there. No API key
needed: Farm Stories never uses your Claude account ([docs/AI.md](docs/AI.md#use-claude-desktop-instead-the-farm-stories-connector)).

**Settings › AI.** One switch turns every AI feature on or off for the farm. When it's off, nothing is sent to Claude
or the computer model, and the planner says to turn AI on first. **Your own Claude API key** goes here too: paste,
test, replace or remove it, with the steps to make one in the Claude Console. Farm Stories ships without a key; each
person brings their own. The key is kept on the computer where the farm lives, in your private settings folder,
never in the farm file, backups or phones ([docs/AI.md](docs/AI.md)).

**Plans you can read and print.** A new plan comes in parts: a short overview, notes under headings, year by year,
all 12 months, and what never to plant. They sit in tabs beside the map (Overview, Year by year, Month by month, What
to plant). Older plans are split the same way. **Print** puts it all on paper, with the plan's tasks from the Planner
and their steps.

**A PDF or a photo picked with File on the map** opens in Sketch, to trace over, instead of an error.

**Trace over a sketch of the land** (desktop map, **Sketch**): a PDF (an FMB, a village map, a surveyor's plan) or a
photo of a paper sketch. Put it in its place with two points (click a corner on the sketch, then where it really is;
then a second one), make it see-through, and draw the boundary and plots over it. Shown on this computer only; the
sketch isn't kept.

**A surveyor's CAD drawing (DXF)** comes in with **File**, like a KML: its closed shapes (lines drawn one by one are
joined), with their layer names. In UTM near the farm it goes straight to its place; in the surveyor's own grid you
place it with two points, at its real size. AutoCAD's own DWG format can't be read: the app asks for a DXF.

**Phone: irrigation zones look as on the desktop**: a faint wash and a thin dashed edge, no name, so they no longer
look like plots.

**Phone: finding where you stand waits for the satellites.** A phone without a SIM or mobile data gets no help
finding the GPS satellites, so its first fix can take a minute or two even in the open; the app gave up after a few
seconds with "No GPS fix yet". Now the map's location button, **Point**, **Plant here** and **Near me** wait up to 90
seconds, saying "Looking for satellites… 25 s", and use a position the phone found in the last few minutes at once.
When there's still no fix, it says why: location not allowed for the app, location switched off, or the
satellites not found yet, with what helps.

**Fixed: "Claude only" in the planner said "Cannot reach the farm"** when this computer's model was chosen for the
journal in Settings: the planner sent that choice to Claude as a model name. It now asks Claude Opus, and anything
else Claude refuses comes back as a message instead of a dropped connection. The farm story and certification
ideas had the same slip.

## 0.9.5 (beta)

**Phone: choose the map's kinds one by one** (☰ on the map): each kind of area (boundary, plots, groves, beds,
buildings, roads and yards, irrigation zones…), each kind of line and point, and the plants, with how many the farm
has; "all" and "none" for each group. Irrigation zones no longer pass for groves.

**Desktop map's filters list every kind** of area, line and point, with 0 beside those the farm has none of, so an
emptied kind (groves after taking them off) stays there to tick.

**Phone: the sync pill at the top** of every page says when the phone last synced (or how many things wait, or
"Syncing…"); tap it to sync now, hold it to open Sync. The dot is green while the farm is in reach.

**Phone: Done on the Sync sheet** closes it every time: taps on the sheet could reach the page under it.

**Phone:** Cancel on the log form (and back to the plant it was opened from); Done closes the Sync sheet after a sync.

**Android:** release builds are shrunk and obfuscated with R8, as Google Play asks (smaller app).

**Where is my farm** is tidier: the home as a card, each device once as a tile, old ones folded away, and a button to
take off old entries of devices paired again. **Sync now** stays in the sidebar when this computer is the home.

**Put a plant the farm already has on the map, from the phone:** Plant here offers the kind's plants that have no
place on the map yet (often from farmOS), and saving puts that plant there instead of making a new one.

**Phone Settings and Sync:** Settings shows the farm's current address and last sync; Done on the Sync sheet closes
it; the address is kept once typed; "Synced with <farm> on <computer>".

**Copy buttons** beside the computer address, pairing code and other codes in Settings: selecting them and pressing ⌘C
didn't work.

**Which nursery, who gave it:** picking A nursery, A gift or Seed asks for the name (desktop and phone).

**Find a kind on the map:** ⌖ beside each kind (or ticking it) zooms to those plants and rings each with its name.
Searching kinds also lists plants not on the map yet, to open and place.

**Sync now on the desktop,** and the open page shows a phone's entries as soon as they arrive.

**Pick a day on a calendar on the phone** (Plant here, harvests, work days, money): a month at a time, or jump to
a year, instead of a day a tap.

**Choose what the phone map shows:** only the plants, or only the pipes, and so on (☰ on the map).

**No waiting when the farm is on your server.** The desktop now makes your changes on its own copy at once (the map,
registers, plants, tasks, money, the journal, undo) and sends them to the server behind the scenes; the farm's news
(a phone's entries) comes back within a minute. The sidebar says where it stands: all saved, sending, offline, or a
change the farm didn't take. The phone sends what you keep within about ten seconds and brings in the farm's news
every couple of minutes, downloading only what changed. Needs the farm server updated to this version.

**Where the farm lives, in order** (Settings › Where is my farm): the home that is in charge first, then this
computer and each phone. "Make this computer the home…" when the server gives trouble, and "Make the server the home
again…" later.

**Back up now shows what it is doing:** a bar with how far it is, then "Backed up just now" or why it didn't work. An
older failed try no longer looks like the answer.

**Home opens faster.** The nature score, "What nature saved you", the web of life and a period's figures are worked
out once and kept until the farm changes, so opening Home again is instant.

**Crowns on or off** (desktop map). The circles round each plant are its crown, drawn at about its real size; the new
Crowns button hides them so only the plant icons show. The map remembers the choice.

**View only** (desktop map). The lock at the top of the map's tools hides drawing, moving and undo, so you can look
around without moving anything by mistake; measuring, crowns, 3D and Grow still work. The map remembers it.

**Plant here on the phone asks what the desktop asks.** Where it is: where you stand (GPS) or a spot you tap on
the map, which the GPS never moves; the phone remembers which you use. Then the kind (with the farm's kinds suggested
as you type), the tree a climber goes up (the nearest free one within 3 m is chosen), a photo (into its story), the
variety, how many, the day, where it came from (and the mother plant of a cutting), its height, how it looks, its
own name and a note.

**The keyboard can always be put away on the iPhone:** a Done bar sits above it, and dragging a form down takes it
away. The number pad has no return key, so "How many" could trap it before.

**A work day's pay is worked out again when Paid is left empty** on the desktop (their day wage × the days, at
the wage agreed for that day). The desktop sent the empty box as "no pay", so nothing was worked out. To fill in
days already saved, open one with Edit and press Save changes.

**Edit in a register shows its form.** The form opens at the top of the page; pressed far down the list, Edit
seemed to do nothing. Now the page scrolls up to it (work days, harvests, stock, nursery and every other register).

**Measure a plant's height with the phone.** Say how far you stand from it (metres, or steps), aim the line on the
camera at its foot, then its top: the phone's tilt gives the height, offline, on any phone. On a plant's page
("📐 Measure its height", kept in its story at the next sync) and in Plant here, next to "Height now".

**Registers: Edit on another row opens that row.** With a form open, pressing Edit on another row (or "+ A day")
kept showing the first row while saving onto the second, so what you typed seemed to vanish and could land on the
wrong line. Now an unchanged form moves straight to the new row; a changed one asks: Save it, Don't save, or Keep
editing. **A worked-out pay follows the days:** change a work day from 1 to 0.5 days and its pay halves; a pay typed
by hand stays as typed.

**Suggest groves.** On the map, Groves works out groves for you: plants standing close together become one grove,
cut by height on a slope (about three levels at most) and into parts of about 2 acres at most; or, for a farm with
few plants yet, the land cut into upper, middle and lower blocks. You see them on the map, untick or rename any, and
add them in one step (one Undo takes them back). "Start again" redoes groves already drawn: those named a grove are
offered for removal; a road or pond zone on the grove layer is only removed if you tick it. Plots stay.

The height measure now says on its first screen how it works and what it needs for a good answer.

**"Which blocks" lists each block once.** A land record named like the plot drawn for it ("Upper" in the papers and
the "Upper" plot) showed twice; the plot is offered now. Two blocks that really share a name say which is the plot
and which the grove. The Mac's typing suggestion bubble no longer pops up in the block and plant search boxes.

- **Work and labour: click a bar to see what's behind it.** Click a person in "Where the labour went" and the register
  shows only their days, with their work broken down by kind (or, for a work, block, crop, gender or month, by the
  people who did it). Click it again, or "Show everyone", to see all days.
- **Work and labour: pick the days.** This week, this month, last month, the last 30 days, a year, or your own dates.
- **The register shows every day.** It has its own card that scrolls with its headings kept in view, and says how
  many days it holds.
- **Moving valves, pipes and plants on the map feels quick.** A moved or reshaped shape shows at its new place at
  once instead of waiting for the farm to reload, and corner snapping no longer works out every corner of the farm
  at each mouse move.

## 0.9.4 (beta)

**Go to a place on the map.** Type a village, town or landmark and the map goes there, so drawing a new farm starts
in the right place. Desktop: "Go to a place" at the top of the farm map. Phone: the map's search box finds plants and,
when asked, places. Only the words typed go to OpenStreetMap's place search, and only when you press Search.

**Karnataka: a farm's outline from its survey number** (desktop, Map › Survey no.). It asks K-GIS, the state's
land-map service, only when you press the button, and saves the outline as a farm area. Only whole survey numbers,
and only in Karnataka for now; [how land records work in other states](docs/LAND-RECORDS.md).

**Phone map on Android, smoother and smaller:**
- Your position is drawn from the phone's own GPS once a second, with its accuracy circle, instead of the map's
  slower location engine that jumped about. A fix much rougher than the last good one is skipped.
- The four actions (Plant here, Point, Walk, Tap points) are one slim row, so the map keeps the screen.
- In the Plant here form, moving on to the variety, count or note keeps that box above the keyboard; the day is
  picked with ‹ and › instead of typed.
- After saving, a note says what was saved and a ring marks it. Tapping a plant saved on the phone but not yet on
  the computer says so (its story opens after the next sync), and the map redraws right after any sync.

## 0.9.3 (beta)

**AI is off until you switch it on.** A new farm's journal is kept as written, and no AI reads it until you choose to
in the journal's settings. Farms that already use it keep reading.

**Getting ready to sign the Windows app:**
- There is a Microsoft Store package.
- The Windows installers show what Farm Stories sends where before they install.
- There is a [privacy policy](docs/PRIVACY.md) and a [code signing policy](CODE_SIGNING_POLICY.md).

Signing itself starts once the Store and SignPath accounts are set up ([how](docs/WINDOWS-SIGNING.md)).

**The phone app is on Google Play, as a test any farmer can join:** join the
[testers group](https://groups.google.com/g/farm-stories-testers), then
[become a tester on Play](https://play.google.com/apps/testing/org.hearthewild.farmstories). The Play copy and the
APK from this page are signed alike, so one updates the other and keeps your records
([how it was set up](docs/GOOGLE-PLAY.md)).

**Phone:**
- On Android, the keyboard no longer covers the box you are typing in: the pairing code, the Log forms, the map's
  Plant here sheet and the journal editor now move up above it.
- Picking a plant in the map's search closes the keyboard, and the keyboard's Search key goes to the first plant
  found.

**Offline AI, set up from the app** ([#42](https://github.com/hearthewild/farm-stories/issues/42)):

- The Journal's settings check whether Ollama is installed and running, and whether a model is there.
- They also check this computer's memory and free disk, say plainly that offline models are heavy, and say which
  model it can run well, or whether to choose Claude instead.
- A model downloads only when you press *Yes, download*, after seeing its size and a reminder to use Wi-Fi, not mobile
  data.
- The download isn't offered when the disk is too full.
- A new farm's first entries no longer fail with "no computer model yet": they wait quietly. Once a model turns up,
  they are read, with a one-line notice.

## 0.9.2 (beta)

**Bring your history from farmOS.** Kept your farm in [farmOS](https://farmos.org) 3, your own or hosted? Open
**Settings › Bring in from farmOS**, type its address, your username and password, and Farm Stories reads it all in:

- your plants and fields, plantings, harvests, feeding, work, observations, equipment, photos and documents;
- logs not done yet become to-dos; harvests become harvest lots in kg;
- a plant already on your map gets its farmOS history instead of a copy;
- times land on your farm's own days, in its time zone.

Nothing changes in farmOS, and the password is used once and not saved. Run it again any time: only what is new is
added. On a farm with its own server, the server does the import. There is also a command for very large farms.

**Also in this version**, fixes from a careful review before release (each has its issue on GitHub, #7 to #39):

- **The farmOS import:**
  - It is safer: files are saved under their own number, the sign-in never goes to another site or over plain
    http, and there are limits on size and time.
  - It is sturdier: one import at a time; it stops cleanly when Farm Stories closes, and says so after a restart.
  - Every failure gets a plain message, and the summary counts photos it couldn't fetch.
  - "Bed 1" and "Bed 2" stay apart, Watermelon isn't Melon, and a log's type decides what it is. Every plant a
    seeding names is planted, and a second run neither doubles a plant nor leaves a done to-do open.
- **What to grow:**
  - A new farm with no numbers yet no longer shows every crop as a good fit.
  - Comparing with the public soil map says what it changes. Low organic carbon is marked low, and crop cards say why
    a crop needs care.
  - Waiting on the public soil map has a 4-minute limit.
  - Bigger text, better contrast, narrow windows, and your units from Settings.
  - The crop table says where its numbers come from.
  - Plan my farm is never sent your land records' names.
- **The weather station:** "Make a new key" works on a Mac, the midnight reading counts in its own day, and the setup
  lines are easy to copy, with your farm's address filled in.
- **Main buttons** are green again.
- **Behind the scenes:**
  - The tests run on every change.
  - Releases are built from pinned, checked packages.
  - Photos keep their orientation and colour when their location is taken out.
  - The publishing check looks inside pictures and videos.

## 0.9.1 (beta)

**What to grow**, much improved:

- **Your own soil tests are used where they belong.** A test filed under an area is used for that area, and for the
  areas drawn inside it. A test kept on a land record with no shape on the map reaches the drawn area of the same name.
- **A partly tested farm says so.** When only some areas have a test, the whole farm doesn't borrow one area's numbers:
  it says which parts are tested and uses the public soil map for the rest.
- **One entry per place** in the area menu, saying where its numbers come from.
- **Compare with the public soil map** from any area, also ones with your own test.
- **New filters:** annuals or perennials, and trees, shrubs, climbers, palms, herbs and grasses. Every crop now knows
  its life span and form.
- **A new look:** the page is now cards with pictures, like the rest of the app.

## 0.9.0 (beta) — first public release

The first version shared beyond one farm. Everything is new to you, so here is what is in it:

- **The desktop app** (Mac, Windows, Linux): the farm map with every plant and its story; the journal; harvests, work
  days and money; papers and a locked vault; nature (birds, insects, the nature score); the weather, with a farm's
  own weather station; water and watering plans; the season planner and to-dos; certifications; reports.
- **The phone app** (Android; iPhone by building it yourself or in Safari from your own server): log in the field
  with no signal, plant stories, the farm at a glance, then sync at home.
- **Your farm, your file.** One file on your computer, a server of your own if you want one, and backups that only you
  can open. No accounts, nothing sent anywhere you didn't choose.
- **Start a new farm** in the app, or turn a QGIS project into one (from the command line, for now).
- **Each farm keeps its own time zone**, taken from the computer, or picked in Settings › Location.

This is a beta: please [tell us](https://github.com/hearthewild/farm-stories/issues/new/choose) what breaks and what
is confusing.
