# Build Atlas · PoE 2

[Русский](README.md) · **English**

[**Download for Windows x64**](https://github.com/gravitaciaxy/build_atlas/releases/latest/download/BuildAtlas-Windows-x64.zip) · [SHA-256](https://github.com/gravitaciaxy/build_atlas/releases/latest/download/BuildAtlas-Windows-x64.zip.sha256) · [All releases](https://github.com/gravitaciaxy/build_atlas/releases) · [MIT license](LICENSE)

Build Atlas helps you plan your next level, compare gear and track campaign progress in Path of Exile 2. Import your character from Path of Building 2 (PoB 2) or start with an example for your class. Calculations run on your computer.

[Version 0.8.6](https://github.com/gravitaciaxy/build_atlas/releases/tag/v0.8.6) includes campaign routes for all 10 classes, public builds to compare and 11 snapshots of game data. Open an item, skill or passive in the knowledge graph to trace its connections, check the source and see what changed between versions.

[Leveling plan](#getting-started) · [Gear upgrades](#economy-calculations-and-optimization) · [Overlay](#campaign-overlay) · [Interactive map](#interactive-map) · [Run from source](#run-in-a-browser-from-source)

**New in 0.8.6** · Open **My build → Shopping plan**, set one budget and search for a set. Build Atlas tests items together in PoB and rechecks each listing before showing a purchase link. Ring, amulet and belt searches now account for bases with no attribute requirements.

## Windows x64 app

1. Download `BuildAtlas-Windows-x64.zip` from the [latest release](https://github.com/gravitaciaxy/build_atlas/releases/latest) and extract **the entire archive** to a new folder.
2. Run `BuildAtlas.exe` in the `BuildAtlas` folder. Keep `_internal` next to the executable. The app requires [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/). You don’t need Python, Git or a separate server.
3. Open **My Build**, choose a class and click **View example**. You can try it without installing the game or creating an account. Select **Change goal → Campaign** to see your class’s four leveling stages.

**Language.** On first launch the desktop app uses Russian if your Windows display language is Russian and English otherwise. The browser version starts in Russian. Click **English** or **Русский** in the top bar to switch. Each profile saves its own preference. The ZIP includes setup instructions in [English](desktop/START.en.txt) and [Russian](desktop/START.txt). The detailed guides linked under `docs/` are in Russian.

### Connect the game and PoB

Open **Files** in the upper-right corner. Build Atlas checks the default PoE 2 folders, Steam libraries and the PoB 2 saves in Documents. For custom installations, choose the paths manually. You can restore auto-detection for either path.

| Goal | What to select |
|---|---|
| Track your area and level | Select `logs\Client.txt` in your PoE 2 folder. To see tips in-game, enable the overlay in **Campaign**. It starts hidden. |
| Find a saved build by character name | Choose the PoB 2 `Builds` folder containing your XML files. Save your build in PoB with **Ctrl+S** first. |
| Show portraits and icons | Click **Download artwork · 8 MB** and reopen **My Build**. Build Atlas saves the images from GGG and PoE2DB locally for offline use. |

You can import an XML file or code, run calculations and browse the database without installing PoB separately. Launching PoB 2 from Build Atlas and using **Latest PoB import** require PoB 2 in its default installation folder. Direct GGG sign-in is disabled in the Windows app.

### Releases and updates

Open **Releases** to see your installed version. A green label shows when an update is available. Click **Releases on GitHub**, download the ZIP, close the app and extract the archive to a new folder. Your profile carries over.

At startup and every six hours, the app checks GitHub for the [latest stable release](https://api.github.com/repos/gravitaciaxy/build_atlas/releases/latest). GitHub receives the Build Atlas version number. Local paths, logs, builds and character data stay on your computer. You can turn off automatic checks in **Releases** and still use **Check now**.

### Where your data lives

The desktop app keeps your settings, progress and saved builds in `%LOCALAPPDATA%\Build Atlas`. It uses local port `18726` with a new session key on each launch. Closing the main window stops the tracker, overlay and local server. Browser history and settings stay in a separate profile.

Links to `127.0.0.1:8726` in this README work when you [run from source](#run-in-a-browser-from-source). In the Windows app, use the matching menu entries.

## Getting started

To load your character, open [My Build](http://127.0.0.1:8726/#character) and choose an import method.

- **Latest PoB import** loads your tree, gear and skills after you import the character into your installed copy of PoB 2.
- Under **Other import options**, select an XML file, paste an export code or find a local save by character name.

Once connected, select **Refresh character** to switch sources or check [auto-refresh](docs/pob-sync.md). See the [GGG account guide](docs/account.md) for character access requirements.

Open **My Build → Combat conditions** to see Rage, charges and their sources. Game imports default to damage after ramp-up. XML files and PoB codes keep their exported settings. Change the scenario to recalculate DPS and use it in equipment and passive comparisons. Your original PoB file stays unchanged.

### Dynamic build

The shopping plan checks your local PoB import and compares whole sets of listed items within a shared budget. **Maps** and **Atlas** update with your character.

After your first import, **My build** reopens the saved character. Advice refreshes with the next import. Resistance gaps and a short passive route are available while PoB runs.

- **What to upgrade now** shows the best slot and estimated gain. Open **All upgrades** for rare item modifiers, PoB comparisons and trade links. Each trial changes one slot. Check prices and availability on the trade site. Enable Trader in Min-max to see live listings with prices.
- **Next point** shows where to start. Open **Tree route** and switch between stages of five points. Damage and defences are compared with the current character at a fixed level.
- **Maps and farming** suggests a map, league mechanics, a useful modifier and a risk for your character. Open **Choose a map and check mods** to paste a Waystone in English or Russian, view Atlas paths and check market prices. **Other farming goals** lists maps and bosses for specific uniques. If your target PoB includes a missing unique with a verified boss source, the build panel shows its source automatically. Check access, unknown modifiers and roll values in game.

### Shopping plan

Check your skill, gear and resistances in **My Build → Shopping plan**. Open **Resistance breakdown** to see the elemental penalty, quest rewards and shortfall for each element below its cap. With a local PoB import linked, Build Atlas checks the snapshot before a live search and before displaying a set. When game tracking is enabled, it also checks your level and encounter settings. If you have changed your gear, repeat the search with your remaining budget. **Trade links** searches individual slots without Trader. Each separate search uses the whole budget as a price ceiling for a single item.

Expand **Attribute limits by slot** to see how much Strength, Dexterity and Intelligence you retain without each old weapon or armour piece. Ring, amulet and belt bases have no attribute requirements. Searches for these slots limit the required level and account for bonuses needed by other gear. Test the actual items together in PoB before buying.

Reopening the same character restores saved filters. After a build change, **Previous trade links** keeps the old searches visible until you refresh them or edit the budget or slots. Generate new links after upgrading from an earlier version.

If PoB reports too many skill groups, expand **Groups counted by PoB** and compare the list with the Skills tab, including alternate weapon sets. Support gems and the default weapon attack do not occupy separate slots. PoB skips the *Purifies on Killing Blow* implicit on swords, so the comparison remains provisional.

Enter a total budget such as **10 ex** and click **Find a set**. All equipment is selected by default. **Auto** weighs damage, defences, resistances, speed and other gains against price and the number of swaps. Every goal preserves the checked PoB stats. Expand the comparison to see each value before and after the swaps. **Elemental caps** favours the least expensive tested set with the same resistance coverage. **Select slots** lets you keep specific items or limit the number of replacements.

- **Find listings** needs an active desktop PoB Trader extension. Keep PoB visible until the check finishes. Each purchase link matches one listing by ID, seller, price and currency at the time of the check. If Trader stops responding, the app explains how to reconnect. For flask and charm searches with an older extension, click **Update Trader** and restart PoB.
- **Filters only** models item properties. The search limits add up to your budget. Prices and availability remain unknown.
- **My offers** compares up to 40 pasted English item descriptions and prices in the selected currency. A stash item can cost zero.

The trade site's Sum ranks an item within one search. PoB recalculates the entire set together, reopens the export and checks the order of changes. If no safe sequence was confirmed, collect the whole set first. Review current listings and refresh your import after equipping upgrades. To refresh the plan automatically, select **Repeat the search at startup and when my character updates** before running the first search. Large searches test a shortlist, so better offers or combinations may exist.

### Reading your plan

1. **Now** marks your stage based on the latest import. Select a later stage to preview its requirements. Your character stays at the same level.
2. **Next step** suggests one action. Expand the gem links to see requirements. A check mark means that support is enabled in this group in the active PoB skill set. Check sockets and compatibility separately.
3. **Passives** compares up to six routes and their initial segments in PoB. The default forecast covers 15 future points. Set 2 to 6 points per stage to adjust the horizon. For a clear and boss pair, each step shows both damage changes. Ascendancy and single-point checks are available separately.
4. Go to **Change goal → Choose a skill** and search for an active gem such as Flicker Strike. You can set a goal before getting the gem and see which requirements you still need to meet. Build Atlas remembers your goal for that character, except in examples.
   You can also choose a guide tree for your class or load a target PoB XML file or code. With a guide, early stages follow your current gem’s progression and the final stage shows the author’s target. With your own export, Build Atlas compares active sets and trees, matching items by name in each slot.

The [leveling guide](docs/leveling.md) lists sample characters, recommendation sources and the scope of pre-release testing.

### Choosing a plan for any of the 10 classes

**Follow your build.** Your saved goal takes priority. For a recognized pair, Build Atlas looks for an endgame goal matching your class, Ascendancy and boss skill. If the pairing is ambiguous, the planner keeps your main PoB skill. For a standard skill gem, you’ll see the stage available at your level, upcoming upgrades and attribute requirements. In **Gear → Vendor search · EN**, copy the search string for your stage.

Build Atlas selects supports from RePoE recommendations using effect types, gem family and your current links. A support’s tier alone can’t tell you the exact level when you can get it. Check damage and available sockets in PoB. For a basic attack, an item-granted skill or an unknown variant, Build Atlas keeps your current links and suggests checking your tree and gear. To see gem progression, select an active skill gem in PoB and refresh the import.

**Follow a campaign route.** Go to **My Build → Change goal → Campaign**. Each class has a [four-stage route](docs/leveling.md) with a main skill, supports and additional actions. Compare these with your imported gems and check the requirements. To keep your current links, select **Build around** followed by your skill’s name. You can also load a target PoB build for any class.

**Duelist routes.** The Knight and Master at Arms plans draw on published guides. Build Atlas combines Cliptis’s early gem links with madarapoe’s transition to Cyclone. Big Ducks and Ronarray offer alternatives using Greentusk. Build Atlas sets stage boundaries using guide data and gem requirements.

### Keeping your character up to date

On Windows with PoB 2 v0.26.0, save your work and close PoB before [installing the optional patch](docs/pob-sync.md#автоматическое-обновление-из-игры) with `pob-refresh.cmd` from the source checkout. Reopen PoB, select your character and enable **Auto-refresh (3 min)**. PoB fetches character data immediately and every three minutes while the build is open. Choose the mode again each time you open a build.

**Save your changes or open a separate build before enabling [Sync editor](docs/pob-sync.md#синхронизация-редактора-pob).** Click **Sync** to confirm. This starts the timer and replaces the level, passive tree, Ascendancy, jewels, gear and skills in the open PoB build. You can lose unsaved changes. PoB doesn’t save these changes automatically. Check the result before pressing Ctrl+S.

Select **Latest PoB import** once in Build Atlas. You can keep playing without saving XML files or repeating the import. After a successful import, **My Build** stores the build in the current profile. Pressing F5 restores it in **Optimizer** too.

While the tab is visible, **Latest PoB import** and **Find in PoB** check local files every 10 seconds, whichever section you’re viewing. **Link PoB XML** checks the selected file every 3 seconds. **Forget build** removes the local copy and stops checks in Build Atlas. To stop PoB’s own requests, clear the checkbox in PoB.

**Level and location.** After **Latest PoB import**, Build Atlas looks for this character’s level-ups in `Client.txt`. A save found by character name works the same way if the name hash matches. The top of the plan shows the latest area and up to five recent level-ups. In the campaign, calculations use a normal enemy at the area’s level, or at your character’s level in town. In story areas the act determines the estimated resistance penalty. Hideouts, maps and separate trials keep the encounter and penalty from PoB. Open **Level and location** to switch back to PoB settings. The original file stays unchanged. See [how Build Atlas picks the data source](docs/pob-sync.md#уровень-и-локация).

### Spending one passive point

1. Open **Passives → Check damage gain per point**. Check your tree and selected skill first. The game log can’t show your full tree, gems or gear. If any of these changed, wait for a refresh or repeat the import in PoB.
2. Confirm you have a point to spend and select **Compare adjacent nodes**. For the best DPS gain that preserves your defenses, you’ll see the node, the path from an allocated passive and the result of reimporting the build. If the original build fails validation, you’ll see the reason immediately.

### Exploring the other tools

The [Optimizer](http://127.0.0.1:8726/#optimizer) uses one build across three modes. You can switch modes without losing drafts until you reload the tab. In [Weapon sets](http://127.0.0.1:8726/#optimizer/weapons), compare your original gear, a pair of one-handed swords and a two-handed sword side by side. The [weapon set guide](docs/weapon-sets.md) includes a worked example, metrics and limitations.

| Section | What to try |
|---|---|
| [Maps](http://127.0.0.1:8726/#maps) | Check a Waystone copied from the game. Update your character to reassess the same stone. Search for a boss, item or map and filter by **Risks for this build**. |
| [Atlas](http://127.0.0.1:8726/#atlas) | Follow the numbered route or select a different node. **Mark as allocated** recalculates the next step. Marks stay on this device for your league. Check available points and map access in game. |
| [Knowledge graph](http://127.0.0.1:8726/#graph) | Try **Check supports** for Arc, **Crafting** for Ruby Ring, **Atlas** or **Maps and bosses**. Each connection has parameters and a source. |
| [Data coverage](http://127.0.0.1:8726/#coverage) | Expand checks with gaps, compare conflicting records and download all gaps as JSON. The self-check report shows when the checks ran and their results. |
| [Versions](http://127.0.0.1:8726/#changes) | Choose two snapshots, click a count in the table and open a card. Search **Stat and connection history** by field, value or connection type. |
| [Market](http://127.0.0.1:8726/#market) and [Meta](http://127.0.0.1:8726/#market/meta) | Compare two price snapshots, see how Ascendancy shares changed and check how many items the graph covers. |
| [Guides](http://127.0.0.1:8726/#market/guides) and [Build history](http://127.0.0.1:8726/#market/builds) | Choose a class and compare two guides’ gems and notable passives. Import two PoB exports to see changes to your tree, gems and gear. |
| [Single item](http://127.0.0.1:8726/#optimizer/item) and [Optimizer](http://127.0.0.1:8726/#optimizer) | Test one swap or find a combination of items and an adjacent passive within your budget, Life and defense limits. |

After the final act, open **Campaign → After the campaign · Atlas and farming** to [choose maps to farm](docs/campaign-farming.md). In **Data → Knowledge graph → Crafting**, you can [find compatible modifiers](docs/craft-audit.md) and check their history. See the [test scenarios and known limitations](docs/acceptance.md) for more details.

## Interactive map

The [standalone map](http://127.0.0.1:8726/map) opens independently of the Campaign tab. The **Data** menu offers the map, the original card viewer and version comparisons. To open a specific snapshot, use `/map?sid=<id>` with the local snapshot ID from the selected card’s **Open graph map ↗** link.

The overview groups records by type. Circle size and line thickness use logarithmic scales. Open individual records to see connections within a type.

- Press `/` to search, select a node and choose a depth from 1 to 3. For large neighborhoods, the map distributes up to 190 visible nodes across branches. The right pane lists all direct connections across multiple pages.
- Toggle groups with the colors at the bottom, zoom with the mouse wheel and drag nodes or the background. Double-click a node to center it.
- **Find path** searches the entire snapshot for the shortest path, following connections in either direction. Arrows retain their original direction. Paths may include recommendations and hypotheses.

Run `.\.venv\Scripts\python.exe -m tools.export_map` to create `var/Build-Atlas-Map.html`. This standalone file opens on Windows and macOS without a server. The exported file has Russian controls. It includes all names, IDs and connections grouped by type in one snapshot, including duplicates. Open cards in the running app for detailed stats, sources and history. Obsidian users can also explore the [Knight subset with a Canvas board](docs/obsidian.md).

## What the graph checks

The 1.0 snapshot built with PoB v0.26.0 contains **172,383 nodes and 585,789 connections**. Each of the [seven coverage checks](docs/coverage.md) examines a specific set of records. A complete ID match between two tables confirms coverage within those tables only. It can’t establish coverage of the entire game.

### Items, crafting and stats

- **Items and crafting.** All 1,910 PoB bases and 10,515 modifier records have exact ID matches in [RePoE 1.0.0.4](https://github.com/repoe-fork/poe2/tree/70f3cab9de23ffec9f1f514741074f02380405ab/data). That export contains 5,921 bases, 18,697 modifiers and 786 crafting groups, including hidden and obsolete records. For an item level 17 Ruby Ring, the `maximum Life` filter finds 3 of 66 PoB options. Tag weight alone can’t tell you the chance of rolling a modifier.
- **Stats.** Build Atlas cross-checked names and technical IDs against PoE2DB for all 667 visible bases with implicit stats. In 383 of 385 entries with mod tables, at least one ID matched within the correct domain. A single base could be identified for 442 of 443 unique item templates in PoB. Guiding Palm variants still need review.

In the graph, `MATCHES_TEMPLATE` means the text fits a pattern. `VERIFIED_IMPLICIT_STAT` checks a specific implicit stat on the base. `CACHE_PARSES_AS` records how PoB’s cache parses a line.

### Skills, passives and the world

- **[Effects](docs/effects.md) and [mechanics](docs/mechanics.md).** The graph links 1,243 gems, 609 spectres, 32 minions and 44 gear combinations. All 4,310 references in their lists resolve by ID in RePoE. Gaps within PoB are listed separately. The graph contains 6,645 rules and 822 conditions covering triggers, exclusions, scaling, conversion and extra damage. The audit flags one invalid declaration in the source.
- **Passives and Atlas.** The [character tree](https://poe2db.tw/us/passive-skill-tree/) confirms 5,422 node IDs. The [Atlas tree](https://poe2db.tw/us/atlas-skill-tree/) contains 281 nodes and 151 choices. The [map catalog](https://poe2db.tw/us/Waystones) has 238 entries representing 219 distinct variants. The graph also records 127 encounters, 16 Waystone tiers, 14 recipes and 19 modifiers.
- **[Areas and monsters](docs/world-data.md).** IDs, names, acts and levels match for all 543 PoB areas. Six base stats match across 100 monster levels. The graph includes 948 monster groups, 1,107 IDs and 220 directed area transitions. IDs for 366 of 609 spectres appear in group or boss lists. Candidates based on names or NPC roles are marked separately.
- **[Where to get an item](docs/drop-sources.md).** Each card distinguishes the acquisition method, drop level and required level. PoB identifies a source for 46 unique items. Dated PoE2 Wiki revisions provide sources for 40 more. The acquisition method remains unknown for 347, and PoB marks another 10 as unavailable.

### Differences between sources

There are 12 differences with PoE2DB across base stats, passive text and boss lists. RePoE differs on 299 modifier levels in the AssassinCoin group and two Energy Blade base names. Build Atlas keeps both values. The [reconciliation rules](docs/reconciliation.md) explain all 313 differences.

For 17 Prospero’s Coin suffixes, the level threshold changed between RePoE exports. The actual level at which they become available in game is unknown, so filtering uses the stricter PoB threshold. The [mechanics review](docs/mechanic-review.md) distinguishes empty declarations and flags from formulas whose applicability is still unproven.

## History and sources

Build Atlas sorts 11 observations by tree family and PoB version. SQLite stores original properties, connections, revision, observation time and SHA-256 hash. Rebuilding identical data reuses the same snapshot. The version list shows the most recent activation for each tree family and PoB revision pair.

| Tree family | Revision | Contents |
|---|---|---|
| 0.1–0.4 | [v0.5.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.5.0), [v0.9.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.9.0), [v0.12.2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.12.2), [v0.15.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.15.0) | Trees, gems, skill rules, costs, items, modifiers, map stats and monster tables. Areas from 0.1, spectres from 0.2 and essences from 0.3. |
| 0.1, 0.2, 0.3, 0.4 | [v0.26.0 archives](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.26.0/src/TreeData) | Character trees and their variants only. |
| 0.5 | [v0.24.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.24.0) | PoB data, character tree and Atlas for this version. |
| 1.0 | [v0.25.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.25.0) | Separate PoB revision with cross-checks for the 1.0 tree family. |
| 1.0 | [v0.26.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.26.0) | Also includes individual card observations, the current map catalog, RePoE data, campaign and guide. |

### Tracing a change in Ice Nova

Open **Stat and connection history** on the Ice Nova gem card. Enter `/props/requirementsByLevel/15/reqInt` and select **All versions**. The Intelligence requirement for a level 15 gem drops from 146 in 0.2 to 113 in 0.3. Click the field path in any change row to explore its history. Build Atlas keeps values by version, including zeros, and labels archived snapshots of the same tree separately.

History distinguishes a missing section, a missing object and an ambiguous match. Stat changes use JSON paths. Incoming and outgoing connections are compared separately. Older passive nodes with numeric hashes also require matching names. An ID summary can reflect a format change, such as a switch to string IDs.

The summary skips additions of `baseTypeId` for bases and `statOrder` for modifiers. Detailed history retains both fields. The exact date when changes took effect on the game server is unknown.

## Economy, calculations and optimization

### Find upgrades on trade

In the [Optimizer](docs/optimizer.md#как-найти-вещи-на-трейде), enter `survivability`, check your league and budget, then click **Find upgrades**. PoB tries unique items from the price snapshot one at a time with your active gear and shows what you gain and lose. Each eligible slot also has a link to search the official trade site for useful modifiers.

Prices and modifier rolls are estimates. To check a specific listing, paste its English item text into **Gear optimization** and enter the listed price.

### Prices, guides and build history

Build Atlas stores [prices, meta and build history](docs/market.md) separately from graph versions. In **Market**, refresh prices manually or opt in to updates every six hours while the app is open.

The four bundled price snapshots each cover 24 categories in Conquerors of Wraeclast on December 15, 2026. The last contained 1,411 entries, with 673 price changes since the previous snapshot.

The guides tab compares passive trees and gems across all ten classes. In your build history, compare a saved stage with a guide author's tree for your class. [poe.ninja](https://poe.ninja/docs/api) provides third-party access to its economy API. Its build and profile APIs are private, so your personal history comes from your local exports.

### Compare gear and passives

The [Optimizer](docs/optimizer.md) accepts up to 20 items across 10 slots.

- **Exhaustive search** checks every gear combination within budget, up to 59,049 combinations per tree. You can also spend up to six shared passive points or reallocate one point while comparing gear. You can stop the search at any time. Results show the top 10 combinations. An incomplete search or warnings leave the optimum unconfirmed.
- **Quick search** runs up to 64 calculations, including your original setup. With two encounters, it checks up to 32 setups. PoB recalculates and reimports the winner.

With two encounters, the lower score determines each setup's rank. In the level 17 Duelist example, a minimum of 360 life and the sample prices yield a winning setup costing 0.3 divines. It has 371 life and deals 33.255 TotalDPS against a normal enemy and 24.528 against a boss.

[Formula checks](docs/mathcheck.md) recalculate resources, defenses, costs, requirements, direct hits, critical strikes and the available components of damage over time, Full DPS and effective hit pool (EHP). The table shows skipped checks and discrepancies. The [PoB engine](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/v0.26.0/src/HeadlessWrapper.lua) still supplies modifiers, intermediate damage values after enemy mitigation and parts of the simulation.

The search covers only the items you supply and the tree depth you select. Build Atlas never buys items or takes actions in the game.

## Campaign overlay

For your first test, run PoE 2 in borderless windowed mode. The overlay appears in the upper-right corner and stays on top of other windows, even outside the game.

- Drag the title bar to move the overlay. Click the diamond to lock its position, the arrow to collapse it or the gear to adjust opacity.
- Use **Back** and **Next** to page through long lists. Click **×** to hide the overlay and reopen it from the [Campaign page](http://127.0.0.1:8726/#campaign).
- On that page you can pass clicks through to the game, pause log tracking or preview another area. A preview doesn’t count as a visit. Manual checkmarks persist. Click **Back to game** to follow your character again.

### What the tracker reads

Build Atlas reads the last 4 MiB of the local `logs/Client.txt` from your Steam or standalone installation, then follows new lines. It recognizes area IDs, English level-up messages and exact NPC lines from `data/signals.json` in the matching area. One example is [Risu's line](https://poe2db.tw/us/Risu%2C_Faridun_Defector) when you open the cage. It discards unrecognized lines and player chat. It never sends commands to the game or reads the screen. See [GGG's overlay guidelines](https://www.pathofexile.com/developer/docs/index).

**My Build** tracks levels by exact character name. **Campaign** uses a separate tracker. On first launch, if it recognizes a single character, it saves a hash of the name and the base class. If it finds several candidates and can’t choose one, set the level manually in **Campaign**. When playing in a party, double-check the character match. The log may mention only one of your party members. You can correct the level in the browser.

The tracker stores a single profile, name hash, checkmarks, visits and window settings in `%LOCALAPPDATA%\Build Atlas\tracker.json` on desktop or `var/tracker.json` when running from source. It tracks area changes and character levels independently. When you close the game, the last known area stays on screen.

### Log path and route coverage

If Build Atlas can’t find the log, choose it under **Files** in the desktop app or provide the path when starting the server from source.

```powershell
.\.venv\Scripts\python.exe -m poegraph.server --log "D:\Games\Path of Exile 2\logs\Client.txt" --open
```

Use `--no-overlay` for browser-only mode. The routes in `data/routes12.json` and `data/routes36.json` cover six acts, including side areas. In towns, `data/hubs.json` prioritizes tips based on the area you came from.

The routes haven’t been verified in a complete in-game campaign run. Check the actual layout, item pickups and quest completion yourself. Mark books and rewards after using them. The tracker recognizes `G_Endgame_Town` for The Ziggurat Refuge and keeps your progress under the original route name. Library of Kamasa, Isle of Decay and Brinerot Cove have no routes.

## Check your build

1. Open [Single item](http://127.0.0.1:8726/#optimizer/item), click **Example**, then **Calculate in PoB**. The Charged Slash example swaps a Bastard Sword for a Rippled Longsword against a level 17 normal enemy. Expect TotalDPS to rise from 28.869 to 47.776, with life unchanged at 334.
2. Paste your Path of Building 2 export code or select an XML file with tree 1.0 active. The limits are 2 MiB for XML and 512 KiB for codes. Build Atlas won’t fetch arbitrary URLs. Clear the example item text and leave the field blank for a baseline calculation.
3. Copy an item with **Ctrl+C** in the English game client. Choose one of the ten slots and paste the full text with **Ctrl+V**. The comparison uses the active gear set and encounter settings from your export. Check your main skill, enemy, requirements and warnings.

This browser keeps snapshots of the last 20 results. Export codes and raw item text are excluded.

### Read the PoB results

The pinned PoB 2 engine runs in a separate process and recalculates stats from scratch, ignoring saved `PlayerStat` values. Build Atlas shows `AverageDamage`, `TotalDPS` and `FullDPS` separately. `FullDPS` depends on the groups selected in PoB. For skills with `showAverage`, `CombinedDPS` may represent a single action.

Single-item comparisons don’t model an ideal rotation, prices or automatically selected alternatives. The checklist leaves your imported build configuration unchanged.

## Knight leveling example

Without a log, a new campaign starts at level 1 in Act 1. The Duelist example starts at level 17 with Knight as its target. Mark rewards manually after using the books from [The Crowbell](https://poe2db.tw/us/Act_1) and [The Lost Lute](https://poe2db.tw/us/The_Lost_Lute). Each gives two points.

At level 17 you have **16 points from levels**. With both rewards marked, your total is **16 + 4 = 20 points** before allocations. Weapon set points are already included. The first two Ascendancy trials count separately.

Across six acts, Build Atlas tracks 12 rewards worth two points each. **How to get it** explains the order of steps, when to return to the NPC and when to use the item. Choose an act to filter the checklist. The model omits choices between alternative bonuses, points already spent, later Ascendancy trials and endgame rewards.

The campaign card follows [levels 16–28 in madarapoe's guide](https://mobalytics.gg/poe-2/profile/bold-shadow-3njee3/builds/34619ce4-84f4-4332-8b09-b52b3d1da37b?ws-ngf5-f7d82102-7e77-4a44-ad24-33b67e8ae7bf=activeVariantId%2C1). The level on the card determines the point budget and whether you meet Cyclone's level requirement. Check the other requirements against your character.

In the graph, follow Knight → Bannerlord → Bannerlord of the Vaal → Vaal Standard (gem and effect) → Blood Ground → Cyclone. Pay attention to the trigger conditions. A second chain links Bloodied Blade, Ready Stance and Charged Slash. The diagram shows up to six neighbors. The full list of connections appears below it.

## Run in a browser from source

On a fresh Windows installation you’ll need Python 3.12 x64 with the `py` launcher and Tk, Git and access to GitHub and PyPI. Run [`run.cmd`](run.cmd) from the project root. It creates a virtual environment, installs Lupa and downloads seven pinned PoB revisions. The initial build and checks can take a few minutes. Once the database is ready, you can browse it and run calculations offline.

The server listens only on `127.0.0.1`. By default, the browser opens [127.0.0.1:8726](http://127.0.0.1:8726/). Keep the server console open. Press **Ctrl+C** in that console to stop the server. Running the script again opens the existing instance.

If an older Build Atlas overlay is still running on port `8726`, `run.cmd` opens the [leveling plan on port 8728](http://127.0.0.1:8728/#character). If another older instance with leveling support occupies that port, the app tries `8729`. The first process still records progress. If it stops, the tracker in the second tab stays unavailable until you restart the first process. The browser keeps calculation and build history separately for each port.

## Self-checks

After your first launch, run `.\verify.cmd` from the project root. It checks that snapshots exist, runs tests, compares levels and individual supports with the original Lua functions, checks SQLite integrity and recomputes SHA-256 over sorted nodes and edges. It writes the report to `var/verification.json`. A failure or skipped test returns a nonzero exit code.

**Data coverage** displays the report when the snapshot ID and checksum match. You can review integrity and knowledge gaps together.

- Across three PoB revisions from v0.24.0 to v0.26.0, full verification covers 1,801,180 pairs of an active effect and a single support, plus 2,304,762 values across two quality settings.
- For PoB v0.26.0 it checks 1,000 baseline character states, covering all ten classes at levels 1–100 with no gear or rewards. Separate scenarios cover combinations of supports and specific builds.

You can run individual checks in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m poegraph.audit --patch 1.0
.\.venv\Scripts\python.exe -m poegraph.audit --patch 1.0 --json --all-gaps
.\.venv\Scripts\python.exe -m poegraph.verify
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tests.test_mechanics --full
```

## Refresh data sources

The build reads seven pinned revisions from `poegraph/build.py`, verifies each Git HEAD and clean working tree, checks archived trees against Git and reads local data. Run network fetchers separately. For a new patch, first check the version, schema and which observations still apply. Never apply current observations to earlier snapshots automatically.

| What to update | Command after `.\.venv\Scripts\python.exe` |
|---|---|
| Offline report on PoE2DB base types | `tools\fetch_bases.py --all --report` |
| Missing cards only | `tools\fetch_bases.py --all --resume` |
| Cards for ambiguous unique items | `tools\fetch_uniques.py` |
| Trees and map catalog | `-m tools.import_atlas --fetch` |
| Game item tables and base monster stats with Git blob verification | `-m tools.fetch_item_data` |
| [Effects](docs/effects.md) and [world data](docs/world-data.md) with hash checks | `tools\fetch_effects.py` and `tools\fetch_world_data.py` |
| Rebuild the current graph from local observations | `-m poegraph.build` |
| Rebuild all 11 snapshots from seven PoB revisions and four archived trees | `-m poegraph.build --history` |

The [economy fetcher](docs/market.md) separately checks the league, timestamps and snapshot integrity. After updating data, rebuild the graph and run `.\verify.cmd`. By default, `run.cmd` passes `--ensure` to reuse existing snapshots on startup.

PoB sources and their [license](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/v0.26.0/LICENSE.md) are stored in `.cache`. Git excludes the `var/poe.sqlite3` database, report, local profile, cache and virtual environment.

## Rebuild the ZIP and publish a release

Run [`build-desktop.cmd`](build-desktop.cmd) on Windows x64 with Python 3.12, Tk, Git and the .NET Framework 4.8 C# compiler. The first build fetches dependencies from PyPI, PoB sources from GitHub and a pinned WebView2 SDK from NuGet.

The packager exports the visible graph versions to a fresh SQLite database and includes local price snapshots, the UI, examples and the calculation engine. It excludes the working `var` folder, logs and user profile. It checks the new archive before replacing the previous one.

1. Bump `__version__` in [poegraph/__init__.py](poegraph/__init__.py), commit the changes and build the ZIP.
2. In [GitHub Releases](https://github.com/gravitaciaxy/build_atlas/releases/new), tag that commit with the same version prefixed by `v`, for example `v0.8.6`.
3. Attach `dist/BuildAtlas-Windows-x64.zip` and `dist/BuildAtlas-Windows-x64.zip.sha256`. Publish the stable release as **Latest**. Users on older versions will see the update on their next check. The app skips drafts and prereleases.

## License

Build Atlas code is available under the [MIT License](LICENSE). See [THIRD_PARTY.md](THIRD_PARTY.md) for third-party terms and game data sources.

Build Atlas is an independent project. Grinding Gear Games has no role in its development and has not endorsed the app.
