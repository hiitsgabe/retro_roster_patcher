<p align="center">
  <img src="assets/logo.png" alt="" width="132">
</p>

<h1 align="center">Retro Roster Patcher</h1>

<p align="center">
  Patch real-world sports rosters into retro game ROMs.
</p>

<p align="center">
  <a href="https://github.com/hiitsgabe/retro_roster_patcher/actions/workflows/ci.yml"><img src="https://github.com/hiitsgabe/retro_roster_patcher/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue" alt="Python 3.11 | 3.12 | 3.13">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT">
</p>

Retro sports games shipped with the rosters of their release year and no way to change
them. This tool fetches a squad from a live sports API, maps each player onto the attribute
scale the game actually stores, and writes the result into the binary team tables of a ROM
you already own — so a 1994 cartridge lines up with a 2025 season.

| Game | `--game` | Platform | Sport | Providers |
| --- | --- | --- | --- | --- |
| International Superstar Soccer Deluxe (SNES) | `iss-deluxe-snes` | `snes` | `soccer` | `espn` |
| International Superstar Soccer (SNES) | `iss-snes` | `snes` | `soccer` | `espn` |
| International Superstar Soccer 2000 (N64) | `iss2000-n64` | `n64` | `soccer` | `espn` |
| Ken Griffey Jr. Presents MLB (SNES) | `kgj-mlb-snes` | `snes` | `baseball` | `espn`, `aaa`, `aa`, `a+`, `a`, `lmb`, `npb` |
| Ken Griffey Jr.'s Winning Run (SNES) | `kgj-wr-snes` | `snes` | `baseball` | `espn`, `aaa`, `aa`, `a+`, `a`, `lmb`, `npb` |
| MVP Baseball (PSP) | `mvp-psp` | `psp` | `baseball` | `espn`, `aaa`, `aa`, `a+`, `a`, `lmb`, `npb` |
| NBA Live 95 (Genesis) | `nbalive95-genesis` | `genesis` | `basketball` | `espn` |
| NHL 2005 (PS2) | `nhl05-ps2` | `ps2` | `hockey` | `espn`, `nhl`, `ahl`, `ohl`, `whl`, `qmjhl`, `echl`, `liiga`, `shl` |
| NHL 07 (PSP) | `nhl07-psp` | `psp` | `hockey` | `espn`, `nhl`, `ahl`, `ohl`, `whl`, `qmjhl`, `echl`, `liiga`, `shl` |
| NHL 94 (Genesis) | `nhl94-genesis` | `genesis` | `hockey` | `espn`, `nhl`, `ahl`, `ohl`, `whl`, `qmjhl`, `echl`, `liiga`, `shl` |
| NHL 94 (SNES) | `nhl94-snes` | `snes` | `hockey` | `espn`, `nhl`, `ahl`, `ohl`, `whl`, `qmjhl`, `echl`, `liiga`, `shl` |
| PES 2013 (PS2) | `pes2013-ps2` | `ps2` | `soccer` | `espn` |
| Winning Eleven 2002 | `we2002` | `psx` | `soccer` | `espn` |

Every provider is keyless: no credential to supply, and no flag or environment variable for
one. WE2002 also gets its menus translated out of Japanese as part of the same run.

**This project ships no game data.** It patches a ROM or ISO you supply, and never
redistributes one. The tests build synthetic images byte by byte rather than committing a
real dump.

Zero runtime dependencies — the standard library only, so it drops into an embedded or
sandboxed interpreter with no wheel to build. Usable as a library or as a CLI, and the CLI
speaks newline-delimited JSON so another process can drive it. It was extracted from a
pygame launcher for exactly that reason; a Flutter app over embedded CPython is the other
consumer.

## Patch without code: Retro Toolbox

[Retro Toolbox](https://github.com/hiitsgabe/retro_toolbox) is the app for this library, a
graphical way to patch a game with no code and no terminal. Pick the game, the league and
the season, check or edit the teams, choose the screen art, and it writes the patched ROM.
It finds the game file already on your device, works with a gamepad, and runs on Android,
macOS, Windows and Linux handhelds. Get it from its
[releases](https://github.com/hiitsgabe/retro_toolbox/releases) or
[website](https://hiitsgabe.github.io/retro_toolbox/).

## Install

```bash
pip install retro-roster-patcher
```

## Quick start

```bash
retro-roster list
retro-roster analyze --rom nhl94.bin
retro-roster fetch --game nhl94-genesis --provider nhl --season 2025 --out rosters.json
retro-roster patch --game nhl94-genesis --rom nhl94.bin --out nhl94-2025.bin --rosters rosters.json
retro-roster images --game we2002 --rom we2002.bin --out art/
```

`fetch` and `patch` are separate verbs so you can inspect — or hand-edit — `rosters.json`
before anything touches a ROM. `patch --season N` does both in one run instead.

## Command line

Five verbs: `list`, `analyze`, `fetch`, `patch`, `images`. `req` below means the verb refuses
to run without the flag, `yes` means it accepts it, `-` means it does not.

| Flag | `list` | `analyze` | `fetch` | `patch` | `images` | Meaning |
| --- | --- | --- | --- | --- | --- | --- |
| `--help` | yes | yes | yes | yes | yes | usage for that verb |
| `--json` | yes | yes | yes | yes | yes | newline-delimited JSON on stdout instead of human text |
| `--game` | - | yes | req | req | req | patcher id from the table above |
| `--rom` | - | req | - | req | req | input ROM or ISO |
| `--out` | - | - | yes | req | req | where to write the rosters file / the patched ROM |
| `--season` | - | - | req | yes | - | season year, e.g. `2025` |
| `--rosters` | - | - | - | yes | - | patch from a `fetch` file instead of `--season` |
| `--fill-from-other-sources` | - | - | yes | yes | - | soccer: give players the main provider has no head shot for the one FotMob has, matched by birth date and name (a few extra requests per team); FotMob is unofficial, so treat it as best effort. Nothing to add for other sports |
| `--slot-map` | - | - | - | yes | - | JSON list of slot mappings |
| `--language` | - | - | - | yes | - | menu language, for a game that ships translations |
| `--no-logos` | - | - | - | yes | - | draw no team logos: by default `we2002`, `iss-snes` and `iss-deluxe-snes` draw each team's logo as its flag and `pes2013-ps2` as its crest, and `nhl94-snes` draws each team's logo on its menus, at center ice and on the title pucks, and `nhl94-genesis` on its team screens and at center ice; with this flag a team keeps the striped (`we2002`) or two-band (`iss-snes`) flag, and `pes2013-ps2`, `nhl94-snes`, `nhl94-genesis` and `kgj-mlb-snes` (which draws each club's logo on team select, Today's Game and the season screens) and `kgj-wr-snes` (which draws each club's logo as the spinning coin of the intro, team select, the VS pick cube and the VS screen) the cartridge's or disc's logos |
| `--fix` | - | - | - | yes | - | `nhl94-genesis`: apply one of the cartridge's optional fixes, as nhl94.com's ROMs do; repeatable. `weight_fix` (the check at $13D72 counts the checker's weight against him and his target's for him, so the lighter player wins), `sock_fix` (sprite pieces drawn over the socks) and `head_fix` (heads two frames draw on the wrong body). `nhl94-snes`: `y_button_fix` (a checked player down on the ice stands up at once when Y is pressed) and `extra_attacker_fix` (an extra attacker who is also in the lines never comes on when the goalie is pulled or on a power play), McMarkis's. Also the NHL94SNESVault's options: `manual_pull_goalie` (L+R pulls the goalie or puts him back, with a beep), `defense_control` (Def. Control on for both teams from the first face-off), `lines_any_position` (Edit Lines lets a forward play defence and a defenceman forward), `one_minute_penalties`, `real_time_clock` (the game and penalty clocks run in real seconds) and `thirty_second_periods` (Game Setup offers its hidden 30-second periods). Without it the cartridge's code stays, and a re-patch without a fix puts the cartridge's code back |
| `--blank-unused` | - | - | - | yes | - | `we2002`, `iss-snes`, `iss-deluxe-snes` and `pes2013-ps2`: empty the name and flag (crest) of every slot the slot map leaves out; `iss-snes` and `iss-deluxe-snes` blank their player names too. On `pes2013-ps2` with a fill, only the kind of slot the fill leaves alone (clubs with `--fill-nations`, national teams with `--fill-clubs`; not with both) |
| `--fill-nations` | - | - | - | yes | - | soccer: fill the slots the slot map leaves out with today's top national teams by FIFA ranking (see [National teams in the free slots](#national-teams-in-the-free-slots)); not with `--blank-unused`, except on `pes2013-ps2` |
| `--fill-clubs` | - | - | - | yes | - | `pes2013-ps2`: fill the club slots the leagues leave with today's best European clubs by UEFA coefficient (see [European clubs in the free slots](#european-clubs-in-the-free-slots)); `--fill-clubs=champions` takes this season's Champions League clubs first. Goes with `--fill-nations` |
| `--libertadores` | - | - | - | yes | - | `pes2013-ps2`: put this season's Copa Libertadores clubs (ESPN `conmebol.libertadores`) in the Copa Libertadores mode's own 38 clubs (see [The Copa Libertadores and the Champions League](#the-copa-libertadores-and-the-champions-league)) |
| `--image` | - | - | - | yes | - | `SLOT=PNG`, repeatable: replace a screen's art (`we2002`: `title`, `menu`, `boot`; `pes2013-ps2`, `nhl07-psp`, `nhl94-snes`, `nhl94-genesis`, `kgj-mlb-snes`, `kgj-wr-snes` and `iss-deluxe-snes`: see the per-game table) |
| `--provider` | - | - | yes | yes | - | data provider, when the game offers more than one; for the hockey games one or more other leagues, comma-separated (`--provider liiga,shl`), see [Other hockey leagues](#other-hockey-leagues) |
| `--league-id` | - | - | yes | yes | - | provider league id |
| `--cache-dir` | - | yes | yes | yes | yes | where caches and generated assets live |
| `--assets-dir` | - | - | yes | yes | - | directory of user-supplied assets, read only |

`--json` and `--help` are accepted on either side of the verb. `analyze` without `--game`
probes every registered patcher and reports the ones that recognise the file. `patch` needs
exactly one of `--season` and `--rosters`; both, or neither, is a usage error.

### What each game requires

| Game | Requires |
| --- | --- |
| `iss-deluxe-snes` | `--league-id` for `fetch` and for `patch --season`, and `--slot-map` for every `patch`: the slots are the cartridge's 36 national teams (0-35 in the game's team order, Italy first; `analyze` lists them). The USA cartridge only (2 MiB, title SUPERSTAR SOCCER 2), `.sfc`/`.smc`, with or without a copier header. Each mapped slot gets the club's 20: the club's starting XI (see [Soccer lineups](#soccer-lineups)) in the formation nearest the club's own (full backs on the flanks, attacking midfielders forward), then the bench; names in the game's 8-letter menu font (the initial and surname when it fits, `I.Gomes`), the position code and nine skills, each ranking his season's stats against his position group in the league fetched (as `iss2000-n64` does: speed and dash his youth, curl crosses, cross accuracy and free-kick goals, shot power shots and accuracy (a keeper's long balls), intelligence passes and pass and long-ball accuracy, balance tackles won, interceptions, clearances and blocks (a keeper's save rate and clean sheets), jump height and headed goals (a keeper's height and save rate), dribble fouls drawn and dribbles, stamina minutes per game) and taking the value at that rank of the cartridge's spread for that position; a skill none of whose stats he has gets the position's median. Byte 6 of the skill record is the alternate look (bit 4) and a star's own hair style (low nibble, cleared); every byte of the record is identified. The cartridge has 16 formations, which team select prints and the match plays; the patch writes one of eight, the shapes real clubs play (`formations`: 4-4-2, 4-3-3, 4-5-1, 3-5-2, 3-4-3, 5-3-2, 5-4-1, 4-2-4). The slot's team record becomes that formation's default, and a club with no formation keeps the slot's own. A place is the record's index and its line comes from the formation, not from the player's shirt number (byte 5 of his skill record): the patch used to follow the numbers and stood a player on the wrong line in 15 of the 36 nations. Each line seats its players on its places by role. Each position code comes from the player's role, kept to one that can play his place's line (the code of a wing back or holding midfielder plays defence or midfield, that of an attacking midfielder or winger midfield or attack), so the game marks nobody out of position. Kits are colours (shirt, shorts and socks for both kits) plus the team's chest design, the nearest of the cartridge's own to the kit's pattern, drawn in its flag colours; `{"template": n}` copies nation n's kit (`kit_templates`, previews by `kit_preview_png`). The shirt numbers take the fixed colour that reads best and the clash class follows the shirt. Team select's team photo wears the home kit: its shirt, shorts and socks colours, the plain or striped shirt by the kit's pattern and its own stripe and collar colour (the secondary). Each club's crest becomes its flag (24x16, three colours; the flags move to bank $AF's free space), its name is redrawn on the scoreboard (32 pixels), in the big team-select letters and on the cup screens, the clubs fill team select's first pages together, and those pages are labelled with the league's name. Main-menu games start with the first two clubs. National squads (league 2021) keep the nation's name, flag and kits. `--blank-unused` empties the nations no club or squad took. Screen art (`--image`, `images`): `konami` (256x224, the Konami logo screen, revealed by its sweeping line; 44 colours), `title` (256x224, the whole title under the sprite lettering, PRESS START and copyright: the brush, ball and photos give way to it; 90 colours) and `menu` (256x256, the wallpaper the menus scroll, 15 colours in 128 tiles, shown darker, and with red and blue swapped on the CPU's team select). New streams take the cartridge's places of the ones they replace and the free runs outside bank $AF; the ROM stays 2 MiB, and a photo that would not fit is drawn in fewer tiles (a status line says how many). Player looks: a team draws its players in two looks, its own (a hair colour and five skin shades in each kit palette) and an alternate one that players with skill-record byte 6 bit 4 wear, plus the keeper's; `patch` measures each player's head shot, picks the pair that fits the team best (the own look the majority's, ISS's rule) and puts each outfield player in the nearer. Any of the cartridge's six skin ramps and six hair colours can be either look (the patch writes their records into bank $89's free space); the close-ups after an own goal and the heads in the team photo follow. A patched player never keeps a cartridge star's hair style, and one without a usable photo counts as the plain default (pale skin, black hair). `patch(looks=False)` leaves the looks as the cartridge had them (library API only). Checked in Mesen 2 through the intro, every main-menu mode and a match, and the looks and team photo on Atletico-MG and Cruzeiro. |
| `iss2000-n64` | `--league-id` for `fetch` and for `patch --season`, and `--slot-map` for every `patch`: the slots are the cartridge's 100 national teams (0-99 in the game's team order, Germany first; `analyze` lists them). The USA cartridge only (game code NISE), `.z64`, byte-swapped `.v64` or word-swapped `.n64`. The patched image stays 16 MiB: rewritten assets are re-compressed (an optimal parse of Konami's LZ, smaller than the cartridge's own) and go back in place or in room the patch freed, because some emulators read only 16 MiB and then draw headless players and broken flags. Team select opens on the clubs' page. Each mapped slot gets the club's 22: the club's starting XI (see [Soccer lineups](#soccer-lineups)) in the cartridge's formation nearest the roster's own (4-4-2, 4-5-1, 4-3-3, 3-5-2, 3-6-1, 3-4-3, 5-3-2; a fetch sets it to the lineup's shape, and an edited one is written too), each line seated on the formation's places by role, side and depth (a full back takes the widest place on his side, a deeper role a deeper place), then the bench by starts; names in the game's 8-character name code (accents dropped), real shirt numbers (ESPN's when it is in 1-63 and not worn already, else the lowest free one), position, height and build (the weight the game shows), and every rating ranking his season's stats against his position group in the league fetched, counts per 90 minutes pulled toward the group's rate, and taking the value at that rank of the spread of the cartridge's own players in that position (determination goals and goals per shot, shoot shots and shot accuracy, curve crosses, cross accuracy and free-kick goals, jump height and headed goals, keep fouls drawn and dribbles, defence tackles won, interceptions, clearances and blocks, passing passes and pass and long-ball accuracy, stamina minutes per game; speed and dash youth, because no provider measures pace; a keeper's goalkeeping, defence and jump his save rate (saves over saves and goals conceded) and clean sheets); a rating none of whose stats he has gets the position's median. The 23 special techniques the Member screen lists go to as large a top of the group as holds each on the cartridge (heading to the best headers, long pass to the best long passers), the ones nothing measures to nobody; the roles word (the aptitudes the Member screen shows) is his role's, and the foot the one he takes his shots with (right below 10 shots). Not identified: bits 23-28 of the special-technique word and the word after it (cleared), bytes 0x0C-0x0F, 0x12-0x13, 0x15-0x17 and 0x32 (kept as the record has them) and 0x2C, a second keeping skill no screen shows (the position's median). Byte 0x31, the lateral lean the match weighs when the ball is out on a flank, is the median of his role's side. The team-select AT and DF ratings come from the XI. With `looks` (the default) each player's skin tone, hair colour and a matching face (bearded or bald when the photo shows it) come from his head shot. Each club's name (ESPN's short name when the full one runs past 13 letters) replaces the country's on every menu, team select's region label over mapped clubs becomes their league (as many whole words as fit 12 letters: BRASILEIRAO, PREMIER), and its crest (ESPN logo or `logos/<team_id>.png` under `--assets-dir`) becomes its flag on team select, the lineup screen, the VS banner, the flags in the stands and the match scoreboard; `--no-logos` keeps the flags. Screen art slots `menu`, the wallpaper behind every menu (312x236, 256 colours; World League, Training and Option tint it purple, yellow and green), and `title`, the whole PRESS START screen (320x240 in 15-bit colour, the ISS 2000 logo and copyright lines included; the game draws only PRESS START over it, and shows texels 4-316 x 1-237); a title too busy to fit the room the cartridge has left drops to 256, 128, 64, 32 or 16 colours rather than grow the image. The cartridge's other screens are the menu wallpaper, 3D scenes or small sprites. `national_slot_map` pairs 97 of the 100 nations with ESPN's national teams (league 2021; Latvia, North Korea and Nepal have none), so a caller can fill the slots no club takes with today's squads; a national side keeps the cartridge's name, flag and region label. Kits: each mapped club gets its catalogue kits (or its ESPN colours), or the ones `kits` gives, as colours over the slot's own design: the game draws each team's first and second kit from a 512-byte record of 16-colour palettes (assets 627-635, record k and k+106, k per team measured in the emulator), shirt, shorts, socks and waistband; the patch recolours each part's shading ramp, the shirt's trim in the secondary colour, and a striped design's stripes in the secondary colour or, for a plain kit, the shirt's. The design itself (Argentina's stripes) stays the slot's. Checked on team select and in a match. Checked in Mupen64Plus-Next on team select, the lineup, the Create Player screens, the title and a match. |
| `iss-snes` | `--league-id` for `fetch` and for `patch --season` — there is no default league. `--slot-map` for every `patch`: the ROM's 27 slots are national teams and the data is a club league, so there is nothing to match them by. An 8 Mbit (1 048 576-byte) SNES dump, headerless or with the 512-byte copier header. Two different checks, on purpose: `patch` refuses only a file too short to hold the 297 600 bytes this patcher writes, because that one provably cannot be patched, while `analyze` additionally reports `is_valid: false` unless the file clears the 1 MB floor and all 27 entries of each of three pointer tables — selection-screen names, in-game name tiles and team descriptions — dereference to something the writer could use. That second check is a guess about content, so it never blocks a `patch` the user asked for by name. Run on the retail cartridge in Mesen 2: the patched ROM boots, and the team screen shows the new names and eleven. The eleven is the club's starting XI (see [Soccer lineups](#soccer-lineups)); places the lineup leaves open go to the season's most frequent starters, so a player with no starts never takes a place from one with starts. The cartridge has no formation id: a team's formation is a record of eleven places, and its player k stands in place k. `patch` writes each club the retail record of the formation nearest its own, one of seven (4-4-2, 4-3-3, 3-4-3, 5-3-2, 4-5-1, 3-5-2, 4-2-4; a club with no formation or lineup gets the shape its slot had, or, with `order_as_given`, the 4-4-2 the suggested order is cut for), and prints that shape in team select's label (`Offense 4-4-2`). Each starter takes the place of his role and side: a full back the widest place on his side, a deeper role a deeper place. Each name is the first name's initial and the surname when that fits the eight characters (`I.Gomes`), else the surname; names that would still merge within a team are told apart by first name. Each player's nine abilities (three speeds, kick power, shooting, technique, stamina, defense, offense) are written where the game reads them, scaled into the ranges the original players use: shooting from goals and shots on target, technique from pass, long-ball and cross accuracy (each pulled toward his position's rate and ranked in it), stamina from minutes per game, kick power from passes per game, offense and defense from goals and assists and from tackles and interceptions, moved off his position's retail median; speed comes from position and age, because ESPN measures no pace. Every bit of the 6-byte record is identified. Shirt numbers are unique 1-15 per team. The ability layout was checked in Mesen 2 against the four bars of the pre-match Substituting screen. Each team's crest (its ESPN logo, or `logos/<team_id>.png` under `--assets-dir`) becomes its flag, 24×16 pixels in four colours on white, wherever the game shows a flag: team select, the cup's group table, the league's fixtures, Substituting, the VS banner and the match scoreboard (seen in Mesen 2). At that size fine lines and lettering are lost. All 27 flags share 2 688 bytes; when the crests do not fit, the largest crest that saves bytes by losing a colour loses one, down to two, and only when none can does the largest fall back to the two-band flag in the team's colours. Each of those is reported as a status line, and then the number of crests drawn. A team without a logo gets the two-band flag, and so does every team with `--no-logos`. The flag's first palette entry is also the colour of the team's shirt numbers on both kits (seen in Mesen 2), so it holds a colour that reads on every shade of both shirts: the crest's own when it stands out enough (by brightness first, then red-green hue), else the best of the crest's colours and red, yellow, blue, white, black and grey, with a near tie going to the brighter contrast. A crest without that colour gives up the one it misses least, and the flag's other colours take whichever order of the next three entries compresses smallest. Under budget pressure a crest loses colours one at a time, and only a crest that can lose no more falls back; with real crests nothing falls back, but two-colour crests far from the number colour can, on some kits. A team that keeps the cartridge's flag but gets new kits has that flag redrawn the same way. Eight teams (Holland, England, Denmark, Norway, Ireland, Belgium, Austria, Russia) borrowed a partner's flag on the team-select and table screens; each now has one of its own there, in OBJ tiles those screens leave unused. Every mapped team gets home and away kits in colours and a chest design from its pattern (see Kits). `--blank-unused` empties every slot the slot map leaves out: no name on the team-select screen, in its description or on the in-game name tiles, a transparent flag and blank player names; its kit and abilities stay, and it can still be picked and played (seen in Mesen 2 on team select, the International Cup group table, the World Series fixtures and through a match). Player looks: a team draws its fifteen in two looks, its own palette (a hair colour and five skin shades before each kit) and an alternate one that players with b5 bit 6 wear (a skin ramp and a hair colour from shared records in bank $85, through the tables at $81:8D3C and $81:8D74, traced in the code at $80:ADDA), and the keeper a third of his own. `patch` measures each player's head shot (complexion and hair colour, as the other games do), picks the pair of looks that fits the team best, the team's own look always the majority's because the coin toss before kick-off draws the captain in it, and puts each outfield player in the nearer; the keeper gets his own. The looks are the cartridge's own skin ramps and hair colours; an alternate look takes only what a shared record holds (four skin ramps, five hair colours), and the three records nothing on the cartridge points at are given the missing ones. A player without a usable photo counts as the plain default (the lightest skin, black hair). `patch(looks=False)` downloads nothing and leaves the palettes and each slot's bit 6 as the cartridge had them (library API only). Checked in Mesen 2 on the palettes in CGRAM and in a match (Atletico-MG against Flamengo, 2026). |
| `kgj-mlb-snes` | No `--league-id`, and it *refuses* `--slot-map`: it matches each team by its abbreviation. A 2 097 152-byte (16 Mbit) SNES dump, or the same grown to 4 MiB by an earlier patch, headerless or with the 512-byte copier header, and no other size. The team tables are located by searching the image for a 14-byte marker rather than at a fixed offset, which is what makes the header need no arithmetic. `analyze` reports `is_valid: false` when that marker is missing, and also when it matches within 25 280 bytes of the end of the file, because the 28 team blocks would then run off the end and every write would be silently dropped. Each club's 25 records are its lineup, the bench, five starters and five relievers. The lineup is the regulars, by season starts with each start in the club's last ten games counting as ten more (a catcher, a first baseman, three infielders, three outfielders, a batter ESPN lists at DH competing for the outfield, and the next-most-used non-catcher as DH; an NL club bats eight, sitting the weakest bat by OPS of the first baseman, outfielders and DH, and its pitcher ninth), in the order ESPN's last ten games batted them, which is also the order `suggest_squad_order` gives the editor. Ratings come from each player's full ESPN season line (one request a player, cached) on the cartridge's own scales: BAT from AVG, POW from isolated power, SPD from steals and triples, DEF from dWAR per fielding inning (his ESPN fielding line), SPD and CON from K/9 and BB/9, and FAT from innings per appearance (pulled toward his group's by 300 innings and 10 appearances). DEF and FAT rank him against the fetched league's players listed at his position, or its starters or relievers, and take the value at that rank of the cartridge's own spread (starters FAT 5-10, relievers 2-5, a closer 2 as every closer on the cartridge, so nobody tires after seven pitches); a rating whose stat is missing, or rests on under 100 plate appearances or 20 innings, takes its position default alone. The record's other nibbles were traced through the game's one record reader ($85:D738): 0x11's high and 0x14's low nibble and the high nibbles of the four stats are masked off wherever they are read, so 0x11's and 0x14's are written 0 and the stats' as the cartridge's digit counts, and a pitcher's whole 0x0C is his FAT. The cards show the real AVG, HR, RBI, W-L, ERA and saves, and both the batting hand (switch hitters included) and the throwing hand are written; a player ESPN lists as throwing with both arms throws left if ESPN lists him at first, in the outfield or at DH, and right elsewhere. A bench short of position players takes spare pitchers as IF with the game's own pitcher batting (2/1/3/3). Names: accents become plain letters, apostrophes go, hyphens stay (on the cards and the derby list; the at-bat label's font draws the hyphen as a period, P.CROW.ARM). Each player has his own look on the Line Up and Bullpen cards and in play, where the cartridge's one look used to go on everyone: his complexion from his ESPN head shot (the face's ITA, cut into the game's six tones; about one face in eight comes out a tone off, mostly between the middle tones), his build from his height and weight (small, average, tall or big at the plate; average, heavy or tall on the mound), and his head, hair colour, stance, arms, bat colour, at-bat animation and delivery a stable pick from his ESPN id among only the values the cartridge's own 700 players use (one past them glitches or hangs the game), hair and facial hair following the skin tone as the cartridge pairs them; a teammate whose card would look like another's is picked again. A player without a head shot, or every player without the `images` extra (said in a status line), gets a complexion weighted like the league's faces. Head shots are about 185 KB each, so a whole league's first patch downloads about 130 MB into the cache. With Seattle or Tampa Bay patched, a #24 on the Mariners or in the AL All-Stars' place no longer gets Griffey's own head and blonde hair (one byte, the jersey compared at $85:D1C7). `patch(looks=False)` keeps each slot's cartridge look (library API only; the CLI has no flag for it). The Home Run Derby's six batters, their cards and the names on its Select Player screen, become each league's three home-run leaders among the patched players (its two pitchers stay). A save made after Team Edit keeps its names for the edited teams, and an all-zero save blanks every name on any KGJ cartridge. Each club plays as today's: its city and nickname (team select, the standings, the season news), its full name on Today's Game (the nickname alone when both run past the 18 characters the screen shows, so DODGERS, GIANTS, PHILLIES, NATIONALS, GUARDIANS, ATHLETICS), its ESPN abbreviation on the scoreboard, and the Athletics' city is SACRAMENTO, where they play from 2025 to 2027 (ESPN gives none). Houston takes Milwaukee's AL slot and Milwaukee Houston's NL slot, so both bat by their league's rule and sit on its team-select page and in its standings; the slot keeps its 1994 ballpark. Each team-select page is in alphabetical order, ST LOUIS read as SAINT LOUIS as the cartridge sorts it (the logo moves with the team), and the three-division standings show today's divisions (the 1993 two-division format is left as it was). Uniforms take the club's ESPN colours over the cartridge's design for the slot: the cap, and every part of the batter the cartridge draws in the cap's colour, in the club's colour; the parts it draws in a second colour (stripes, often the bill, piping) in the alternate colour, or in the club's colour when the alternate is too light to show on a white or grey jersey; the jersey's and pants' whites and greys stay, and a black cap keeps the cartridge's ramp of dark greys. The fielders' cap and sleeves take the club's colour, their trim the alternate, and a jersey the cartridge draws in the cap's colour (the All-Stars', Chicago's black home) the club's colour; the fielders' colours also dress the pitcher on the mound and on the Bullpen cards. Each club's logo, its ESPN one or `logos/<team_id>.png` under `--assets-dir`, is fitted into the game's 40x40, drawn with the other 29 (the All-Stars' included) through one 15-colour palette the patch computes, which costs busy logos some detail (needs the `images` extra), and the season schedule draws them in it too; a patched ROM patched again with the same logos comes out the same, the All-Stars' logos being drawn from the cartridge's own each time; `--no-logos` keeps the cartridge's. Logos and uniforms are stored in the image grown to 4 MiB and the game's archive pointed at them. Arizona and Tampa Bay, who did not exist in 1994, take the two All-Star teams (`ARI` or `AZ` the National League's, `TB` the American League's, so `analyze` lists 30 slots): the All-Star menu's ALL-STAR GAME option reads ARIZONA-TAMPA and plays Tampa Bay against Arizona with their own 25 players (written to blocks of their own in the image grown to 4 MiB, which the game's player reader is pointed at), lineups of nine with a DH (the game always holds it in Baltimore's park, with the DH), the bench, rotation and bullpen, and their names, abbreviations, logos and home uniforms, which they also wear on the road (the cartridge has no road uniform for these two teams); a season's All-Star break plays them too. They have no place in Single Game, Season or World Series: the team-select grid's 28 logos fill the 1 024 tiles a background can address and its menus have no free cell, and the schedules, standings and division tables hold 28 teams. The Home Run Derby, under the same menu, still pits each league's three home-run leaders against each other (patched clubs, Arizona and Tampa Bay included), but its Select Player cards and batters show the two teams' logos and uniforms, which the derby takes from the same team numbers. Without either club in the rosters its All-Star team stays as the cartridge has it, and `patch(all_stars=True)` keeps both (library API only; the CLI has no flag for it); a ROM patched with them keeps them on a later patch without them. Checked in Mesen 2 on both team-select pages, Today's Game, a game (scoreboard, batter and fielders), the season standings and schedule, and the All-Star screens; Arizona and Tampa Bay on the All-Star menu, team select, Today's Game, every Line Up and Bullpen card of both, a game played computer against computer into the fifth inning, and the Home Run Derby (a season's All-Star break was not reached). Screen art slots `title` (the stadium behind the intro swing, the title, every front-end menu and, dimmed, the season and World Series result screen: 30 colours, 256 tiles; the game's logo, PUSH START, Ken Griffey Jr., the menu boxes, the result text and the copyright stay over it) and `boot` (the Nintendo screen at power-on: 90 colours, 848 tiles; the 176 tiles the credits after it and the hidden credits draw from stay). `images` exports PNGs; `--image` stores the pictures in the image grown to 4 MiB and points the game's archive at them, the cartridge's own left where they are, so a patched ROM can be patched again; an image whose art entries are neither the cartridge's nor a patch's is refused. Checked in Mesen 2 with photos at those budgets on the boot and title screens, the intro, every menu, the hidden credits, team select, Today's Game and a game, and, reached only by jumping to them, on the result screen and on a screen ($85:C4E2) that shows the game's logo over the stadium, probably before a game. |
| `kgj-wr-snes` | No `--league-id`, and it *refuses* `--slot-map`: it matches each club by its abbreviation (`HOU` to the cartridge's 21st slot, `MIL` to its 6th, `TB` and `ARI`/`AZ` to the two hidden slots, `ATH`/`OAK` and `CWS`/`CHW` to their clubs). A 4 194 304-byte (32 Mbit) HiROM dump of the USA cartridge, headerless or with the 512-byte copier header, or the same grown to 8 MiB by an earlier patch, and no other size; the title in the HiROM header is checked. The patched image is always 8 MiB ExHiROM (map 0x35 in both headers): the names, coins, wordmarks and title picture live in the second 4 MiB and the game's directories are pointed at them, the cartridge's own left where they are, so a patched ROM patched again with the same rosters, logos and picture comes out byte for byte the same; mednafen (snes_faust) boots it, and emulators and flash carts that take ExHiROM (snes9x, bsnes, the SD2SNES line) should. 34 slots: 28 clubs (National League 0-13, American League 14-27 as the team-select grid lays them out, WEST, CENTRAL and EAST being the slot order itself, so Houston keeps its slot in the AL Central and Milwaukee its slot in the NL Central), the two All-Star teams (28, 29) and two hidden slots (30, 31) that take Tampa Bay and Arizona; `analyze` lists the 30 club slots. Tampa Bay and Arizona are not on team select: in an EXHIBITION or 1P VS 2P game (not 1P VS COM), on the VS screen hold L or R and press X, X, X, Select for Tampa Bay or A, A, A, Select for Arizona (the cartridge's own codes, read at $C3:8C49); the player whose controller enters it takes that club. Each club writes 15 batters and 10 pitchers; a short squad is topped up from the club's cycled players so every slot has a full card. The lineup is ESPN's last ten games' order with the positions the cards show (DH, 1B, 2B, 3B, C, SS, CF, LF, RF); the batting hand (switch hitters included) and the throwing hand are written. Names are 14 characters: a longer name keeps the surname and folds the first name to its initial (J RODRIGUEZ), accents become plain letters. Each card shows the real G, AB, R, H, 2B, 3B, HR, RBI, BB, SB, AVG and SLG, and for pitchers W-L, saves, G, IP, H, ER, BB, K, ERA, baserunners and strikeouts per nine; the two bars per rating (hitting against left and right, power, speed, arm, fielding; velocity, control, stamina, fielding, throw) rank each player on the cartridge's own spread of that rating, fielding by position, and a pitcher's special pitch is a stable pick weighted like the cartridge's. The All-Star teams are rebuilt from the best patched players of each league (pitchers by ERA among those with 20 innings). Each player's look byte takes his complexion from his ESPN head shot (three tones, measured on the batter at the plate) and one of the cartridge's two heads per tone from a stable pick; a player without a head shot, or every player without the `images` extra, draws a tone weighted like the league's faces; `patch(looks=False)` keeps the cartridge's (library API only). Each club plays as today's: its nickname in the three lists the game walks (team select, the scoreboard and the pop-ups), its ESPN abbreviation on the scoreboard, its city and nickname as the white wordmarks of the VS screen, drawn in Pillow's default face (without the `images` extra the wordmarks are skipped with a status line and the roster patch still applies). Each club's logo, its ESPN one or `logos/<team_id>.png` under `--assets-dir`, is drawn as its spinning coin: eight sprite objects per club (head on, three turning away, edge on, three turning back) on a 48x48 canvas, all 32 (Tampa Bay and Arizona included) through the seven coin palettes the game hands out by code, which the patch writes alike (the cube's greys kept, eight colours from one quantisation of every picture); the two All-Star shields are redrawn from the cartridge's in those colours; `--no-logos` keeps the cartridge's coins. Uniforms stay the cartridge's for each slot (the batter, fielder and pitcher colour tables are documented in the ledger of the work, not yet written). Screen art slot `title` (the picture behind the title, Griffey over the stadium: 256x224, 255 colours in one palette, cut into the cartridge's own 869 tiles, 27 cells of which share a tile; PRESS START and the credits are sprites over it); the Rareware boot screen is not a slot. `images` exports it as a PNG. Saves made on the stock cartridge keep its 1996 names. Checked in mednafen: the intro parade, team select of both leagues, the VS pick cube, the VS screen, Line Up and Bullpen cards, a game, the All-Star Game, the title, and Tampa Bay and Arizona through their codes in an exhibition (VS screen, coin and scoreboard). |
| `mvp-psp` | No `--league-id`, and it *refuses* `--slot-map`: it matches each team by its abbreviation. An **uncompressed** ISO 9660 disc image, and at least 686 122 913 bytes — `database.big` sits at a fixed sector 334 832 and runs for 386 977 bytes, so a shorter file does not contain the data at all. Two different checks, on purpose: `patch` refuses only a file that fails that arithmetic, because it provably cannot be patched, while `analyze` additionally reports `is_valid: false` unless the compressed section headers are where this game puts them *and* the disc's own `team` table carries at least one of MVP Baseball's 30 team ids. That second check is a guess about content, so it never blocks a `patch` the user asked for by name. A patch can still fail late, and loudly: `database.big` is a directory and 18 compressed tables, each in a fixed allocation, so if a rebuilt table compresses larger than its allocation the run raises rather than silently keeping the original (a table that fits takes its new length in the directory). Every rating is the value at the player's rank among the league's players of his group of the disc's own spread of it: contact and power from his splits against left- and right-handers, fielding from his fielding line against his position, a pitcher's fastball from his strikeouts, its control from walks and WHIP, its movement from ground balls and ERA; a rating his line has no stat for is his position's median on the disc. Bats and throws are ESPN's (a player listed as throwing with both hands throws left only when he bats left and plays first or the outfield); a pitcher's windup and the way each of his pitches breaks are the disc's commonest for his throwing hand. The statistics tables are his own: his season, his line against left- and right-handers, his career (the season when ESPN has none); a player without a line shows zeros, as the disc's rookies do. He takes an audio id no recorded name answers to, so the booth never calls him by a 2005 player's name; the game shows a portrait only for an id the disc has a picture for, and 153 of those are nameless, so 153 players with a head shot, about five a club from the top of its lineup, get it drawn there and the rest show their 3D head. Salary: the disc's lowest for one year under three seasons of service, otherwise the median of the disc's players of his age. The lineups against left- and right-handers are the same (ESPN gives one). Not identified: `attrib` column 29, `playerattrib_swingtype` (0 or 1; a weighted pick of the disc's batters' values is written). |
| `nbalive95-genesis` | No `--league-id`, and it *refuses* `--slot-map`: it matches each team by its abbreviation, Toronto and Memphis taking the East and West All-Stars' slots (New Orleans has none: the Slammers are a custom team). Also writes team names, team-select ranks, crests as logos (`--no-logos`), skin and head from each head shot, the five starters' intro portraits from their head shots, and each player's real season totals. A 2 MB (2 097 152-byte) Genesis dump. `analyze` reports `is_valid: false` unless all 360 player pointers resolve, which rules out every file shorter than 2 064 604 bytes — the ported reader's own 1 572 864-byte floor accepts those and then silently patches nothing for the last twelve teams. |
| `nhl05-ps2` | No `--league-id`, and it *refuses* `--slot-map`: it matches each team by its abbreviation. An **uncompressed** ISO 9660 disc image. Two different checks, on purpose: `patch` refuses a file whose ISO 9660 directory places `DB.VIV` past the end of it, because a truncated archive silently decompresses short and would be written back to the disc corrupted, while `analyze` additionally reports `is_valid: false` unless `DB.VIV` is a BIGF archive holding an `nhl2005.tdb` that decompresses to a TDB. That second check is a guess about content, so it never blocks a `patch` the user asked for by name — `patch` reaches the same fact with a better message, naming the archive's actual file list. Patches the 30 NHL club slots, and Seattle and Vegas take the East and West All-Star sides, which Play Now lists right after Washington (exhibition games, at the All-Star game's arena). Each club gets its whole squad, in the given order, as many as the 30 to 40 roster rows the disc gives it hold (a goalie only in a goalie's row); Seattle and Vegas, which play exhibitions only, take the rows the clubs leave and are cut first, down to a dressed lineup of 2 goalies and 18 skaters, before any club loses a player. Free Agency's 120 places show the players a team had no row for, then today's NHL free agents, from the NHL API's player search on either provider (the players it shows without a team whose last season is this one or the last, best first by NHL games, those without one last and rated from an empty line, retirees among them since the search does not tell them apart; on the NHL API only when the season asked is the current one); a place no current player reaches keeps the disc's 2004 free agent, since Season mode breaks on a shorter list (checked in PCSX2). The disc's All-Star rows point at NHL players' bios, so the two sides play on roster rows the clubs left, whose bios no other row, free agent or minor-leaguer shows; their names change in the team table and, by string id, in the front end's text in all five languages. Every rating field of the disc's SPAI and SGAI (25 per skater, the three four-bit AI biases among them; 22 per goalie, five style fields among them) ranks the player's own season against his group's (forwards, defencemen, goalies) in the league fetched and takes the value at that rank of the disc's own spread, on its 0-49 scale (the game shows a stored value plus 50, and 49 as 98); the stats each one ranks were chosen by how well they rank the disc's own players by their 2003-04 seasons (`stat_mapper.SOURCES`), and a rating his line has no stat for gets his position's median on the disc. Writes each player's ESPN head shot as his portrait (needs Pillow), his flag, birthplace and age, and his skin tone measured from the head shot (`SKIN`; a plain pale default without a photo, an East Asian citizenship Richard Park's own shade). The game draws a player's face from the texture his `ART_` names, not from `SKIN`, so each player also gets the disc's generic face toned to his shade over his `GAMEDATA/FACES.VIV` texture, thumbnail included, and the generic head it is unwrapped for (on the old player's head it lost its eyes) (`patch(looks=False)` keeps the disc's faces and tones); players past the new squad leave the team. Each club's current crest goes over its four front-end logos, and Seattle's and Vegas's over the All-Star sides' three (`patch(logos=False)` keeps the disc's; on the NHL API, which sends no crests, each club takes ESPN's for its code); the Thrashers and Coyotes slots take the Jets' and Mammoth's names, arenas, menu text (the front end's own abbreviation too, `PHO`, and the `TEAM_ABBR_PHX` the scoreboard looks up), wordmark and crest at centre ice; the Jets wear the Winnipeg Jets classics the disc files under the Coyotes (white away, blue home, blue third: their jerseys' archive entries point at the classics' data and their menu pictures are redrawn), and Utah wears two jerseys drawn from the Coyotes' own, brick red turned black with Utah's crest on the chest and shoulder, numbers alike, and offers those two alone (`patch(jerseys=False)` keeps the disc's jerseys); Seattle and Vegas play on the 2005 All-Star game's centre ice instead of Atlanta's; `patch(images={slot: png})` replaces the `boot`, `title`, `legal` and `menu` screens (`export_images` writes the disc's own); the menu and title pictures are EA's packed 8-bit shapes and the faces its tighter 4-pixel packing, both decoded in `formats/ssh.py`. The game loads the roster saved on the memory card at boot, over the disc, so the patched executable saves in a folder of its own (`BASLUS-21001` plus three characters from the new `DB.VIV`): a save made with the retail disc or another roster is never loaded over the new one. Player Information's season and playoff pages read a player's NHL seasons from `nhlstats.tdb`: each written player gets his own (on the NHL API his career, one request a player, cached; on ESPN his last season's line alone), newest first when the tables, full on the disc, run out of the room the players no list shows any more leave; the old player's international tournaments and trophy links go, every table keeps the record count the disc gave it (NHL 07 shows no one's seasons otherwise), and a player without an NHL game shows no season, as the disc's rookies do. The pages leave out every season after the game's own last one, list and career totals alike, so the seasons go in the game's calendar, as ages do: the last one fetched shows as the game's last (2003-04 here, 2005-06 on NHL 07), the others counting back from it. His draft year (moved the same way) and pick (`YEAD`, `POSD`; "Not available" for an undrafted player, and on ESPN, which sends no draft) and his rookie flag (`ROOK`: no NHL game before the season) come from the same career. A new skater wears a visor (`HELM` 1), as every player who has entered the NHL since 2013 must, and a goalie a mask (`HELM` 2). Not identified / no source: `PCBI`, `ODBI` and `SPBI`, three four-bit AI columns no screen shows, are named after their columns only (`PCBI` and `ODBI` are ranked on the stats that rank the disc's own players best, `SPBI` keeps the position default); aggression, `SPBI`, `PADL` and `FLOP` follow no stat a provider counts and keep the position default, and `STYL` is always butterfly; `AUDI` (the commentary's name clip), `HBRA`, `STIC`, `NECK`, `TUCK` and `SKAT` keep the bio's value. Checked in PCSX2 against the retail US disc. |
| `nhl07-psp` | No `--league-id`, and it *refuses* `--slot-map`: it matches each team by its abbreviation. An **uncompressed** ISO 9660 disc image — a `.cso`, `.zso`, `.jso` or `.dax` is refused by name, with a message saying to decompress it, rather than reported as the wrong game. Two different checks, on purpose: `patch` refuses a file whose ISO 9660 directory places `db.viv` past the end of it, because a truncated archive silently decompresses short and would be written back to the disc corrupted, while `analyze` additionally reports `is_valid: false` unless `db.viv` is a BIGF archive holding an `nhlbioatt.tdb` that decompresses to a TDB. That second check is a guess about content, so it never blocks a `patch` the user asked for by name. Checked on a real disc (`ULUS10131`) and played in PPSSPP: ratings go in on the game's own 0-49 scale (shown as 50-99), weight as pounds above 150 and height as inches above 54. Every rating field of the disc's SPAI and SGAI (25 per skater, the three four-bit AI biases among them; 22 per goalie, five style fields among them) ranks the player's own season against his group's (forwards, defencemen, goalies) in the league fetched and takes the value at that rank of the disc's own spread; the stats each one ranks were chosen by how well they rank the disc's own players by their 2005-06 seasons (`stat_mapper.SOURCES`), and a rating his line has no stat for gets his position's median on the disc. Each player's flag, birthplace and age go in as on NHL 2005, whose codes the disc shares; `nhlbioatt.tdb`'s copies of SPBT, SPAI and SGAI are written at their own row of the player. `db.viv` is written in place, or rebuilt compactly when a table outgrows its slot, and the game's cached copy of its directory (`db.bh` in `PRELOAD/FAPT.VIV`) is rewritten to match. Each written player's portrait in `FE/PORTAPT.VIV` gets the provider's head shot (NHL API or ESPN), or the game's own silhouette when there is none (needs the `images` extra; `patch(portraits=False)` keeps the disc's). Screen art slots `boot`, `title`, `menu`, `logo`, `player`, `loading`, `league_badge`, `players_badge` (`images` exports PNGs, `--image` writes every copy of a slot in place, with fewer colours when it would not fit). `patch(texts={id: text})` replaces front-end strings by id; none by default, so EA's copyright notice on the title stays as the disc has it (its field holds only those two lines). The Thrashers, Coyotes and East and West All-Star slots play as the Jets, Mammoth, Kraken and Golden Knights: their names in the team table, the Jets' and Mammoth's arenas, and their names in the menus' text in English, French and German (`FE/LOCAL.VIV` rebuilt, its cached directory `local.bh` rewritten); the abbreviation stays, since the disc names the club's files by it. Each club's current crest goes over its two front-end logos in `FE/TLOGOAPT.VIV` (64x64 and 32x32, in place; ESPN only, needs the `images` extra; `patch(logos=False)` keeps the disc's), Seattle's and Vegas's over the All-Star sides'. Checked in PPSSPP: Roster Management and Play Now show Winnipeg, Utah, Seattle and Vegas with their crests, and a game shows VGK on the scoreboard; the All-Star sides still wear the All-Star jerseys. The game loads its one roster save ("Roster and Settings 1.0") at the title screen, over the disc's rosters, and its EBOOT is encrypted, so the save folder cannot be moved as on NHL 2005: a save made with another roster must be deleted, or replaced in the game with Rosters > Set Default Rosters, then Save Rosters. The disc's All-Star rows point at NHL players' bios, so Seattle and Vegas play on roster rows the clubs left, whose bios no other row, free agent or minor-leaguer shows (a side with too few is left as it was), and a club's rows past its new squad leave the team, so no 2006 player stays on its list with his ratings. Career statistics, draft and rookie flag as on NHL 2005. A new skater wears a clear visor (`VSCG` 1, the visor, `VCGP` 0, its tint), as every player who has entered the NHL since 2013 must, and a goalie the default mask (`HBGM` 0) rather than a helmet and cage (`VSCG` 0), with the default pads (`VCGP` 0), as the Player Editor's equipment page reads them. Known gap: salaries and contract years (`SNHL`) stay the previous player's; no provider sends them. Not identified / no source: `PCBI`, `ODBI` and `SPBI`, three four-bit AI columns no screen shows, are named after their columns only (each ranked on the stats that rank the disc's own players best); `FLOP` follows no stat a provider counts and keeps the position default, and `STYL` is always butterfly; `DVOC`, a bit equal to `VSCG` on every retail bio that no screen showed a change for when set alone, is written equal to it; `AUDI`/`DAUD` (the commentary's name clip), `HBGM` (a skater's helmet), `STIC`, `NECK`, `TUCK` and `SKAT` keep the bio's value. Each written player's complexion is read from his head shot through the same measure the other games use (the lightest without one; `patch(looks=False)` gives everyone that, library API only) and written twice: as the bio's `SKIN` (1, 2, 3, 6, 5 from lightest, as the disc's own faces order them) and as his face, because the game draws the 3D head from the texture the bio's `ART_` names in `GAMEDATA/FACES.VIV` (`FACE<ART_>.msh`, 64x64), not from `SKIN`: the disc's generic face (`FACE9999.msh`) toned to the cheek colour the disc's own faces have for that shade, so no 2006 face stays on a new player (needs the `images` extra). A bio whose `ART_` other bios share, or that has no face of its own, keeps the face it has; on the retail disc 583 of 792 patched players got one. Checked in PPSSPP in the Player Editor's 3D head. ESPN's hockey head shots frame the head small, and a full beard can read a pale face a shade or two dark. |
| `nhl94-genesis` | No `--league-id`. It *refuses* `--slot-map`: it matches each team by its three-letter code. A 1 MiB dump of the retail cartridge, grown to 2 MiB (the battery RAM stays where the cartridge maps it, from 0x200001) and laid out as 32 clubs: the 26 where they were, Columbus, Minnesota, Nashville, Seattle, Utah and Vegas in six new slots, the East and West All-Stars after them, all on Game Setup; New Playoffs' 32 brackets are rebuilt with today's conferences, every club in some, and the other playoff series and night's scores draw from all 32. Each written club plays as today's: its city, ESPN abbreviation (the scoreboard), nickname and arena in its team block, its city on Game Setup's banners (drawn in the cartridge's own banner letters) and on the intermission and playoff banners, the banners, logo box and uniforms in its ESPN colours (home white with stripes in its colours, away in its colour), and its ESPN logo, or `logos/<team_id>.png` under `--assets-dir`, on Game Setup and the other team screens (48x48 on white, 11 colours) and at center ice (in the home uniform's colours, every other pixel left to the ice so it shows as painted under it); the Matchups Overall is recomputed from the written Best line; `--no-logos` keeps the cartridge's logos (logos need the `images` extra). Game Setup used to load all 28 banners at once, which left no video memory for more; each banner is now loaded on its own as it is drawn, as the game does its logos. An image whose code or tables are not the cartridge's keeps its 26 clubs, with a status line. Each slot takes up to 23 players (2 goalies, 14 forwards, 7 defencemen) as far as the space its old roster took allows, names cut to 14 characters. An odd-length name ends in a NUL and a roster in the word 2, as on the cartridge, because the game walks a roster with word reads (without them a patched team crashed Matchups and Player Stats), and the line tables count players from 1 (a patched team used to play each place one player off). Every rating comes from the player's own season, ranked against his group (forwards, defencemen, goalies) among every team fetched and set to the value at that rank of the cartridge's own spread of it: shot power from shots, shot accuracy from goals over shots, stick handling from goals, passing from assists, offensive awareness from points, defensive awareness from plus/minus and blocked shots, checking from hits (size with `--provider nhl`, which counts none), endurance from ice time, shot bias (the CPU's shoot-or-pass lean, which editors call roughness) from goals minus assists, aggression from penalty minutes, fighting (bits 1-3 of the hand nibble, which the game reads to decide whether a player a check injures is out for the period or the game) from major penalties and penalty minutes, and speed and agility from points with youth and lightness; a goalie, in the game's own goalie fields, gets defensive awareness from save %, agility and the glove zones from goals-against and saves, the stick zones from save % and saves, puck control from saves and speed (3 or 4) from save % and wins (see "How a player becomes a number"). Counting stats go per game, pulled toward the group's rate by 20 games, and a stat the line lacks keeps the position's default. Each written player's card (the black-and-white photo Game Setup cycles for the Best line, Matchups shows for the starters and the Player Cards screen lists) is drawn from the provider's head shot or, without one, is the game's own drawing for his role and hand (`patch(looks=False)` gives every player the drawing, with no download; head shots need the `images` extra); teams not patched and the All-Star teams keep the cartridge's cards (a new club no team is mapped to has the All-Stars East's, as it has their roster), and a team an earlier patch drew that this one leaves out gets drawings. Screen art slots `title` (256x224, the picture behind the NHL and NHLPA shields, the NHL HOCKEY 94 letters and the credits, which stay: 3 palette rows less the colours those draw with, 526 tiles) and `menu` (320x224, Game Setup's rink behind the team names, logos and options box: 15 colours, 240 tiles). `images` exports PNGs; `--image` writes each picture into the grown image and points the game's loads at it, the cartridge's own left in place, so a patched ROM can be patched again. Checked in genesis_plus_gx on the title, Game Setup, Matchups, the line editor, Player Stats and a game. |
| `nhl94-snes` | No `--league-id`, and it *refuses* `--slot-map` for the same reason as its Genesis sibling. An 8 Mbit (1 048 576-byte) dump, headerless or with the 512-byte copier header. `analyze` reports `is_valid: false` for a file whose 28 team blocks it cannot find, which includes every file too short to hold the pointer table 927 207 bytes in. Each slot holds two goalies and as many forwards and defencemen as the cartridge's slot (up to its counts), and its header counts what was filled; a re-patch offers the cartridge's counts again, however short an earlier patch left a slot. A team with fewer than two goalies is skipped with a status line and its slot keeps the cartridge's team. The starting goalie is the one who played most (games on the NHL API, wins on ESPN), then the better save %; a goalie on none of ESPN's wins lists counts as one game, so the backups rank and rate by their own numbers. Every rating is ranked as on `nhl94-genesis` (see "How a player becomes a number"), against every player fetched and onto the cartridge's own spread, goalies in the game's own goalie fields; a rating none of whose stats a player's line has (ESPN's leader lists carry each category's top 25) keeps his position's default. Names are folded to ASCII and kept whole up to the 19 characters the game shows: the 28 team blocks are rebuilt in bank $9C, with the padding that ends the bank (every one of the game's team readers is fixed to that bank, so the blocks cannot move into the grown image), and only if that ran out would the longest names lose their first names to an initial. Each patched team's header also gets the nibbles the game simulates the night's other scores from (attack from goals for, leakiness from goals against, ranked against every club fetched: ESPN's standings, the whole league, or the NHL API's club stats; when there are none a status line says the cartridge's are kept), its 1993 power-play and home-ice bonuses set to 0, and the team overall Matchups shows recomputed from the written Best line. `patch` also fixes the cartridge's hot/cold bug, two bytes at $9F:D23A and $9F:D23E: a player having a cold night had each lowered attribute maxed at 15 instead; `patch(hot_cold_fix=False)` keeps the retail behaviour (library API only; the CLI has no flag for it). Each mapped team plays as today's club, grown into a 2 MiB image: its city, nickname, arena (Ron Barr's welcome) and ESPN abbreviation (the in-game score) in its team block, its city on the coloured banners, banners and uniforms in its ESPN colours (home white with stripes in the team's colours, away in its colour), and its ESPN logo, or `logos/<team_id>.png` under `--assets-dir`, on Game Setup, Player Select, Matchups and the pause screens (48x32, 15 colours), at center ice and on the title-screen pucks (in the rink's colours, its white left to the ice; logos need the `images` extra); `--no-logos` keeps the cartridge's logos. Arenas come from a table in the library, since ESPN's are wrong for some clubs. The cartridge is laid out as 32 clubs: Seattle and Vegas take the two All-Star slots, and Columbus, Minnesota, Nashville and Utah four new ones, on Game Setup and in the playoff modes; every per-team table (center ice, logo and banner palettes, uniforms, photos and their palettes, organ songs) moves to the grown image with room for 32 and its loads are repointed, the team list and banner names grow in bank $9C (the banner names move to the end of the bank when today's are too long for their place), and the logo archive holds 34 logos, the NHL shield and NHLPA logo last, where the menus' logo boxes (the NHLPA logo on Team Roster) find them. The 32 playoff brackets are rebuilt with today's conferences (Colorado in the West, Detroit and Toronto in the East), every club in some. The playoff tree has two colours for each of 28 clubs and no room for more: Vegas takes its last two, and Columbus, Minnesota, Nashville and Utah show the colours of the Rangers, Dallas, Buffalo and Seattle there. A slot no team is mapped to keeps its 1994 identity, and an image without the cartridge's tables keeps every team's. Screen art slots `boot` (the EA SPORTS screen, held still: 159 colours, 255 tiles, none flipped), `title` (the whole title screen under the credits and the two shields: 8 palette rows of 15 colours, 318 tiles; its zooming shields and pucks go) and `menu` (the wallpaper behind Game Setup, Player Select, Matchups, the playoff, shootout and password screens and every pause screen: 15 colours, 355 tiles; the game copies the top-left 56x56 logo box over the top-right one, the old blue wallpaper drawn into Ron Barr's outline on Matchups takes the picture's colours, and the playoff bracket keeps the cartridge's wallpaper). `images` exports PNGs; `--image` writes the pictures into the image grown to 2 MiB and points the game's loads at them, the cartridge's streams left where they are, so a patched ROM can be patched again. Each written player's portrait (Game Setup, Matchups, Edit Lines) gets the provider's head shot, in the 544 KiB of the image grown to 2 MiB that team identity and screen art leave: room for about 850, so every player on today's rosters gets his face (632 of 638 on ESPN's 2026-27 rosters; the other 6 have no photo), and were it ever full the faces go first to every team's Best line (the six Game Setup and Matchups show), then to each team's next player in turn; a player without a head shot (the NHL API's grey silhouette counts as none) gets the game's own drawing of a skater or a goalie, so no 1993 face stays on a new player (head shots need the `images` extra; `patch(portraits=False)` keeps the cartridge's, sending only an earlier patch's faces back to the drawing). Faces and drawings are drawn in the slot's portrait palette: the cartridge's own, and for a mapped team a jersey in its uniforms' colours (white, its colour, its alternate), Seattle and Vegas each on their own instead of the All-Stars' shared one. A re-patch redraws the faces of the teams it maps; the teams it leaves out get drawings. Checked in Mesen 2 on all those screens, the attract mode and a match; the 32-club layout in mednafen on Game Setup, Player Select, Matchups, New Playoffs and matches with Utah. |
| `pes2013-ps2` | `--league-id` for `fetch` and for `patch --season` — there is no default league. `--slot-map` for every `patch`: the 139 club slots are named after the game's own clubs (licensed or not), and `analyze` lists them so a league can be laid over any of them. An **uncompressed** ISO 9660 disc image of the US release (`SLUS_219.55`); `analyze` reports `is_valid: false` unless the boot file, `0_TEXT.AFS` and `OVER.AFS` are all in the root directory. A patched club gets its name and three-letter code in every language overlay, its ESPN logo, or `assets_dir/logos/<team_id>.png` when the patcher was built with an `assets_dir`, drawn as its crest (64x64 and 32x32 atlases, each drawn through one palette shared with the flags, so the flags are redrawn through the new palette too; `--no-logos` keeps the originals), and the names and shirt numbers of the players its squad already points at: the club's starting XI (see [Soccer lineups](#soccer-lineups)) comes first, then the bench by position group. Each player gets his own abilities (bytes 48-91 of the 124-byte record, PES 6's option-file layout; read so, the disc gives 91.4% of 6448 PES 2013 ratings pesmaster lists for 208 players exactly and 96.6% within 2): the 26 ratings, the special abilities and cards, form, consistency, injury tolerance, weak foot and favoured side each rank one or more of his season's stats (fetched with the squad: goals, assists, shots, passes and pass accuracy, long balls, crosses, free-kick goals, headed goals, tackles, interceptions, clearances, blocks, fouls drawn, saves) against his position group in the league fetched, counting stats per 90 minutes, and take the value at that rank of the disc's own spread of that field among its players of the group, so the league's best passer gets the pass accuracy of the disc's best. ESPN measures no pace, so speed ranks youth and lightness with fouls drawn. Height and weight are his own, the stronger foot the one he shoots with more, the favoured side his role's. A field whose stats his line lacks, every field of a player without a line, and the fields nothing measures (kick motions, celebrations, growth type, penalties, outside curve, long throw, the trick cards) take the median of his group on the disc. Fame (byte 85 bits 0-2, the stars 7) ranks his match rating, minutes and age. His nationality (byte 112) is his own, mapped onto the disc's 144 by name (ESPN's spellings included: Türkiye, Ivory Coast, Korea Republic, Congo DR...); a nation the disc lacks, or none, takes his team's most common one, and a player who is on the disc and has none keeps his record's. His commentary name (bytes 48-49) is the one of the 2109 Edit Player offers that says his display name or surname, his own disc record's when he is on the disc, else none ("---"): never the old record's player's. The flag of a club record with a fake-named national copy (byte 51 bit 0) is cleared; the abilities-edited flag Edit Player sets (byte 87 bit 5) is written clear. Not identified, left as the record had them: byte 85 bits 3, 4 and 6, byte 87 bits 0 and 4, byte 89 bit 7 and bytes 90-91, and in the look bytes 93 bits 3-7, 97-101, 103-104 bits 6-7, 105-111, 114, 115 bits 3-7 and 116-123 (see `abilities` and `models`). A club or national team with a formation is written one of the 12 presets the PES editor lists over its record in `0_TEXT.AFS` entry 53: six three-line shapes (4-4-2, 4-3-3, 4-5-1, 3-5-2, 3-4-3, 5-4-1), the variant of the shape chosen by the players' roles. The first eleven squad places are the preset's places: the keeper stands in place 0, the ten outfield players are cut into the preset's lines by index, and each line is seated on its places by role, side and depth. Club slots 130 and up have no formation record, as with kits; their formation is kept and a status line says so. A team with no formation is placed as before: each starter takes the squad place whose record holds the position his lineup code gives him (a winger WF, a second striker SS). A written player's registered position comes from his role (a wing back is WB, a winger WF), else from his lineup position or his group, on club and national squads alike, and is his only playable one. The display name is the full name when it fits 15 characters, the shirt name the surname, as on the disc. The league itself is renamed and gets its ESPN logo on the team-select screen for every slot group (England 0-19, France 20-39, Italy 40-59, Netherlands 60-77, Spain 78-97) that received a team (the names are found relative to the untouched "Ligue 1" string, so patch an original disc, not a patched one). National teams are slots `1000` and up (`analyze` lists the 67 named ones; `national_slot_map` pairs them with league 2021, international friendlies, by code then name); a national squad takes over only records no club squad shares and leaves the places it cannot fill empty, and when the squads ask for more such records than the disc has, every squad is cut to the same size (17 for 60 nations over a Premier League patch). A record a patched club shares with a national row is copied for the row first, so the nation keeps its player. With `--fill-nations` the 60 nations' rows (not the seven Classic ones) take today's top nations: a nation the disc has a row for stays in it with the disc's name, flag and kits, and any other takes a free row with its own name, code and flag from the disc's list of 144 nationalities (in every language) and kits in its own colours. With `--fill-clubs` the club slots the leagues leave take today's best European clubs (see [European clubs in the free slots](#european-clubs-in-the-free-slots)): slots 98-125 first (the clubs of no league group, the Champions League's "Other leagues A" and "B"), then the slots of every league group no league takes, then 126-129 (shown in Exhibition only); never the hidden Master League sides 130-138. A club the disc has (Bayern in 104, Barcelona in 80) goes back to its own slot, and a club whose country's league group is free goes into that group; a fill never renames a league group. The Champions League mode offers every club of slots 0-125; its first group, "UEFA Champions League", is 18 more rows of the overlays' team table (326-343) that carry a club's slot (Man Utd 7 ... Shakhtar 124) and wear that club's UCL kits (`0_TEXT.AFS` entry 54 part 7). Every patch points those rows at their club's new name in every language and copies the club's new kits over its UCL kits, so the group shows whatever club the patch put in those slots. Several leagues go in at once by merging their `MappedRosters` (`a.merge(b)`). `--blank-unused` empties the name, code and crest of every club the mapping left out, the name and icon of every league group without a team, and the name of every national team left out (clubs only when clubs were mapped, nationals only when nationals were); `patch(blank_unused="clubs")` or `"nations"` blanks one kind only, which is what the CLI passes alongside a fill. Kits: every mapped club and national team gets home and away kits drawn from colours (`retro_roster_patcher.core.kits.KitSpec`: shirt, secondary, pattern, shorts, socks, sleeves), by default plain kits in the provider's two team colours; `patch(kits={slot: {"home": spec, "away": spec}})` overrides a slot, a spec being a `KitSpec`, its dict or `{"image": png}` (a picture of the kit, read for its colours and pattern by `kit_from_image`; a 512x256 picture for a team with a licensed kit is instead painted into that kit's texture package, re-encrypted, and the kit stays licensed; `{"template": n}` is refused, the disc has no jersey designs to pick from), and `kits=False` keeps the disc's. The disc's shirt template draws vertical stripes and contrasting sleeves, so `stripes`, `pinstripes` and `hoops` become stripes and `halves`, `sash` and `chevron` plain shirts with contrasting sleeves; a kit so written is parametric, drawn from the colours even for a club whose shirt was a licensed texture. Club slots 130 and up have no kit record. Screen art slots `title`, `menu`, `loading`, `match` are UI textures (`images` exports PNGs, `--image` writes them with their own 256-colour palette). A rebuilt entry may run into the sector padding after it but never changes its size field, because the game hangs at boot when an entry's size changes — checked on a real disc in PCSX2. Real names compress worse than the disc's, so when the player entries outgrow that room the records no squad points at are blanked (names and abilities) and the national squads take fewer of them. Each written player gets the generic built face (byte 102 bits 0-1: a face model, licensed or not, ignores skin and hair) with his complexion, hair colour and beard read from his head shot: the complexion (byte 115 bits 0-2, the editor's "Skin Color" 1-6) matched to the closest of the six values the disc draws (the disc's own regional face stays with the nationalities it uses it for), a plain short hairstyle (a stable pick of four, or bald; bytes 92-93, the licensed special-hairstyle flag in byte 99 bit 6 cleared, since a special hairstyle ignores the colour), the hair colour in RGB (byte 94 and bytes 102-104) and a short full beard or none (byte 95, its colour the hair's). The layout is PES 6's (the COFPES option-file editor's), each field checked in PCSX2's Edit Player. A light beard is often missed rather than a clean face given one. Without a usable photo one plain default (pale skin, black hair, no beard); `patch(looks=False)` gives everyone that default (library API only). A player who is on the disc already keeps the disc's own look for him wherever he plays now, licensed face included: the packaged `pes2013_disc_players.json` pairs 244 players with their disc records, 199 in the main table and 45 among the 2012 South American clubs of the Copa Libertadores (`0_TEXT.AFS` entries 48 and 49, 943 records of the same layout, 38 squads of 25), built offline in October 2026 from the disc and ESPN: the same name, nationality (byte 112) and age (byte 113), and a 2010-2014 club in ESPN's team history that is the disc club holding the record; only matches unique on both sides kept (the first generator is in the history of commit 10639e7). A patched player it names gets that record's look region (bytes 92-123) copied over instead of a look read from his photo (seen in PCSX2: Willian Arao at Santos with the face the disc built for him at Corinthians). Checked in PCSX2 on a patched Brasileirão club in Edit mode. |
| `we2002` | `--league-id` for `fetch` and for `patch --season` — there is no default league, and without one both fail with `CapabilityError` before any request goes out. Patch an original disc: the community English translation writes absolute offsets, so on another dump or a disc patched before (its screen files were rebuilt) it would corrupt the menu art; the patcher notices (the screen files no longer parse), restores the output from the input and reports the translation as skipped. Every sector a patch changes is written with its own EDC and parity, which mednafen checks (it repairs a sector whose EDC is stale from the old parity, and the menus lose their text); a disc patched in place (`--out` the same file as `--rom`) keeps the old ones. `--slot-map` for every `patch`: the ROM's team slots are unnamed, so there is nothing to match teams against. Each team gets 23 players: a national slot holds them all, and a Master League club (slots 0-31) fields the same 23, its squad links pointing at the national slot of the same number; the managed club (the game's default team) keeps the game's default squad. The club's starting XI (see [Soccer lineups](#soccer-lineups)) takes the first 11 places: the keeper, then the ten outfield players cut into the formation's lines by index and each line seated on the formation's places by role, side and depth; a second keeper sits. The formation is one of the disc's 16 presets, written into the national slot's record and the Master League club's: eight shapes (4-5-1, 4-4-2, 4-3-3, 3-6-1, 3-5-2, 3-4-3, 5-4-1, 5-3-2), each with one holding midfielder (A) or two (B, when the eleven hold two or more `CDM`). A team with no formation keeps the slot's own preset, and its eleven fill a 4-4-2's places back to front by the positions the lineup gives them. Places the lineup leaves open, or every place when ESPN has no lineup, go to the season's most frequent starters. The bench takes a keeper and one player from each line in turn, up to 2 keepers, 3 defenders, 2 midfielders and 4 forwards, so the first subs cover every line however the eleven was coded; the best of the rest take the last place. A player's position (the byte the game shows) comes from his role: SB for a full back or wing back, DH for a holding or central midfielder, SH for a wide midfielder, OH for an attacking midfielder, CF for a striker and WG for a winger; a player with no role has his squad group's. Shirt numbers are the players' real ones, 1-32 and all different, in the national slot's table and the Master League club's row: a number already taken, above 32 or missing gets the lowest free one. Kits: every mapped team gets home and away kits drawn from colours (`retro_roster_patcher.core.kits.KitSpec`: shirt, secondary, pattern, shorts, socks, sleeves), by default plain kits in the provider's two team colours, painted into the team's 3D kit texture (`TEX_nn.BIN`) and its 2D team-select preview; `patch(kits={slot: {"home": kit, "away": kit}})` overrides a slot, a kit being a `KitSpec`, its dict, `{"image": png}` (the picture itself is mapped onto the texture: chest, sleeves, shorts, socks) or `{"template": n}` (one of the disc's 95 jersey designs, which `kit_templates` lists with a preview of each), and `kits=False` leaves the textures and previews as the disc has them. A spec or picture is painted over a plain white template (Classic England, or the design named) so the texture keeps its folds and seams: `stripes` are 4 px bands running on across the front, sides and sleeves, `pinstripes` a 1 px line every 4, `hoops` 4 px bands down each piece, `halves` the right half of the front with the right sleeve and side, `sash` a diagonal band across the front, `chevron` a V across the chest and `sleeves` contrasting sleeves; the collar always takes the contrast colour, the goalkeeper's half of the page and the number font keep their colours, and a file is held under the 36 864 bytes the game loads of it. Needs Pillow; without it a slot takes the whole texture of the team whose shirt colour is nearest, as before. Each player's look comes from his head shot (needs the `images` extra): his complexion and hair colour are read from the photo and matched to the closest of the values the disc draws (the disc's own regional face stays with the nationalities it uses it for), a shaved head gets the closest crop, height and build follow the provider's height, age the provider's, and hair style and beard are a stable pick spread like the disc's own players; a player without a usable photo gets one plain default look, never the disc's previous occupant. `patch(looks=False)` skips the photos and gives everyone that default (library API only). Checked in DuckStation: the appearance editor cycled through every value, and a Brasileirão line-up at the team photo. |

League ids are the provider's own. ESPN's soccer ids run from 2001 (Premier League) through
2016, in `sports.espn.ESPN_LEAGUES`. An id the chosen provider does not know is reported as
`ApiError: League N not found`.

A slot map is a JSON array of `{"slot_index", "team_id", "team_name"}` objects, which is
what `SlotMapping.to_dict()` produces:

```python
import json
from pathlib import Path

from retro_roster_patcher import SlotMapping

mappings = [
    SlotMapping(slot_index=0, team_id=359, team_name="Arsenal"),
    SlotMapping(slot_index=1, team_id=364, team_name="Liverpool"),
]
Path("slot-map.json").write_text(json.dumps([m.to_dict() for m in mappings], indent=2))
```

### Translations and user assets

`--language` is honoured by games that ship translations — `we2002` takes `en`, `es`, `fr`
and `pt` — and is a usage error on a game that does not, rather than a flag silently
dropped.

`--assets-dir` is a directory the tool only ever reads. Its one use today is the community
WE2002 menu translation `w202-english.ppf`, which this project does not redistribute: drop
that file in and its menu records are merged into whichever language PPF `--language`
selected. Without it the roster patch still applies and the menus stay Japanese.

### Team logos

`we2002` draws every mapped team's logo where the game draws its flag: the
team-select grid, the small flag beside the selected team, and the large flag of
the match intro and scoreboard. The logo is the one the provider publishes for
the team (ESPN's `Team.logo_url`), downloaded once into `--cache-dir` and
rendered with Pillow, so this needs the `images` extra:

```bash
pip install "retro-roster-patcher[images]"
```

Without Pillow the roster patch still applies and the flags stay the striped
default, with one status line saying so. `--no-logos` turns the logos off on
purpose. `--blank-unused` deals with the slots a league does not fill: every
national and Master League slot outside the slot map gets an empty name, a
black kit and a fully transparent flag, so the menus show the mapped teams and
blank entries rather than the 2002 squads. To use your own image for a team, put a PNG at
`<assets-dir>/logos/<team_id>.png` (ESPN's team id, the one in the slot map)
and pass `--assets-dir`; it wins over the download.

How it works, and the limits that follow. A WE2002 flag is a *style* byte per
team (one of 61 shapes drawn as 4bpp bitmaps) plus a 16-colour palette per
team, so each logo needs a style of its own: the patcher picks styles no
untouched team uses first, then the least-used ones, and 53 styles exist, so a
league of more than 53 teams leaves the rest striped. Fifteen opaque colours
and a transparent background is what a style holds, which is what the logo is
reduced to: fourteen of its own colours plus white, because the copies of the
atlas in the stadium files (the sideline and crowd flags a match draws) get
the logo on a white ground, where the menu copies keep it on transparency.
Master League slot 22 draws through slot 10's palette and keeps the striped
flag. The bitmaps live LZSS-compressed in the team select, match HUD, editor
and stadium data files; those are re-encoded, and one that no longer fits
grows into the free sectors after it, with the executable's own file table
raised to match. The rewritten sectors carry fresh EDC checksums but
not recomputed ECC, as with the jersey textures.

### Screen art

`we2002` can also swap the art of three screens for your own PNGs. Each is a
*slot*: the texture page the game draws that screen from, with the pieces laid
out exactly as the game keeps them, so the first step is to export what is
there now and paint over it:

```bash
retro-roster images --game we2002 --rom we2002.bin --out art/
```

That writes `art/title.png` (the title logo, the ball and the credits),
`art/menu.png` (the main menu's ball, "Winning Eleven" banner, "2002" and
glow) and `art/boot.png` (the KONAMI logo and the JFA licence screen). Edit a
file in place, keeping its size, and hand it back on the next patch, either as
`--image menu=art/menu.png` (repeatable) or by leaving it at
`<assets-dir>/images/<slot>.png`. Each piece is reduced to its palette's colour
budget, 15 colours for the 4bpp title and menu, 255 for the 8bpp boot logos,
plus transparency, and the palette records are rewritten with it. The menu
ball's reflection is cleared whenever a menu image is given. The sky of the
title screen and the dark field behind the main menu are not textures and stay
as they are. Needs Pillow, like the logos.

### Kits

`we2002` draws every mapped team's home and away kits, the same `kits` contract
as `pes2013-ps2` (see the library section): the default kits by default (below),
a `KitSpec`, a picture or a template per slot on request,
`kits=False` to leave the disc's. Each team owns a 3D texture file (`TEX_nn.BIN`,
0-62 the national teams, 63-94 the Master League) holding the home and away
kit pages and their palettes, and the game composes the shirt, shorts and socks
from rectangles of that page. A spec is painted into those rectangles over the
art of a plain white template, each pixel's brightness kept, so the shirt keeps
its folds; a picture is mapped onto them (its upper middle on the chest, its
sides on the sleeves, its lower part on the shorts and socks); a template copies
one of the 95 designs as drawn, previews of which `kit_templates(rom_path)`
returns as 96x128 PNGs. To paint the texture itself, `kit_page_png(rom_path,
slot, which)` returns the slot's 128x256 page as a PNG (the regions outlined
and labelled in red unless `guides=False`; `template=n` reads a design
instead), and a 128x256 PNG handed back as `{"image": png}` is written as the
page: opaque pixels of the outfield half replace the art, transparent ones keep
it, so leave the guides out of what you upload. `kit_preview_png(rom_path, slot,
which, choice)` shows any such choice as a 96x128 kit photo before it is
written (`choice=None` for the kit as it is). The goalkeeper shares the page through a palette of its
own and is left alone, as are the shirt numbers. The 2D team-select preview is
a 16-colour sprite palette, written from the same colours (striped kits put the
contrast colour on the collar and shoulder zones). Needs Pillow; without
it each slot takes the whole texture of the shipped team whose shirt colour is
nearest, which is all earlier versions did.

`iss-snes` (and `iss-deluxe-snes`, the same way) takes the same `kits` contract within what the cartridge holds.
Every team draws the same player tiles, so a kit is colours: the shirt in three
shades (body and sleeves alike), the shorts in three and the socks in two, for
home and away; the goalkeeper keeps the fixed green kit. The one drawing a team
owns is an 8x8 chest design in eight poses, drawn in its flag colours (palette
entries 12-15, entry 12 being the shirt numbers), so it is the same on both
shirts and only the home kit's pattern counts. A `KitSpec`'s pattern borrows
the nearest of the cartridge's own designs, nothing new is drawn: `stripes` and
`pinstripes` take Argentina's stripes, `hoops`, `sash` and `chevron` Germany's
chest band, and `plain`, `halves` and `sleeves` a blank chest (contrasting
sleeves and whole-shirt patterns cannot be drawn). The design shows in the
crest's colours, or the two-band flag's without a crest: the flag's last three
palette entries are reordered so the design takes the crest colour nearest the
spec's `secondary` (Argentina's stripes on a template take the crest colour
nearest sky blue), which on a crest without such a colour can be far from it,
and a design in entry 12 (Brazil's badge) is drawn in the shirt-number colour.
A patched team without a pattern gets a blank chest, never the old nation's
design. `{"template": n}` copies one of the 26 national kits, numbered by slot
(`kit_templates` previews each), its chest design included, as the retail
cartridge has it even when the image was patched before; `{"image": png}` is
read with `kit_from_image`. The byte that decides which team changes kit when
two look alike is set from the home shirt (a template's is copied); black and
grey shirts get values of their own, so black meets red without a change.
`kit_preview_png(rom_path, slot, which, choice, home)` draws the pre-match Team
Colors player from the cartridge's own tiles as a 96x144 PNG; for a kit as
written it matches Mesen 2 pixel for pixel, for a `choice` not yet written the
chest shows the colours the patch asks of the crest, and an away preview takes
its chest design from `home`, the team's home kit. `kits=False` keeps the
cartridge's kits and chest designs. Pictures and previews need Pillow.

#### Default kits and the kit catalogue

Every soccer patcher starts a team from `core.kits.default_kits(team)`. For a
club in the packaged catalogue, `src/retro_roster_patcher/assets/kit_catalog.json`,
that is the club's real home and away kit (Flamengo in red and black hoops,
Juventus in black and white stripes, Feyenoord in red and white halves); for any
other team, plain kits in the provider's two colours. The catalogue holds the
footballdatabase.com world ranking's top 100 clubs and every Brasileirao Serie A
club, read from each club's English Wikipedia kit fields for the 2026-27 season
and checked by eye against Wikipedia's kit drawings. It is plain JSON so other
programs can use it: `clubs` is a list of `{name, country, espn_id, names,
wikipedia, ranking, home, away}`, the kits as `KitSpec` dicts (`shirt`,
`secondary`, `pattern`, `shorts`, `socks`, `sleeves`, colours `#rrggbb`). A club
with an `espn_id` is matched by that id only, so a namesake elsewhere never takes
its kit; one without (a league ESPN does not carry) is matched by name.
`assets/kit_catalog/` rebuilds it. Kit colours derived from Wikipedia,
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), Wikipedia
contributors.

### Soccer lineups

Every soccer game takes its starting eleven from `EspnClient.get_lineup`, which reads every completed league match of the season: each match summary lists both sides' formation and matchday squad, starters and bench, and is cached once per match. A league's first fetch reads one summary per completed league match (about 380 for a full 20-club season), later fetches only the new ones.

* **Who starts.** Each player on the current ESPN squad is ranked by how many of his own last 5 matchday squads he started. A match he missed (injured, suspended, not signed yet) never counts against him, so a regular back from injury keeps his place and a player who left never appears.
* **The formation.** Each match's formation is folded to three lines. With one striker, the line behind him joins the attack when it has one or two players, its two wide players when it has three, and nobody when it has four or more: 4-2-3-1 is 4-3-3, 3-4-2-1 is 3-4-3, 4-4-1-1 is 4-4-2, 4-1-4-1 is 4-5-1. The shape is the one used most in the last 5 matches, ties to the latest.
* **Where each plays.** The latest match in that shape gives the places. Players ask for places in the order of their FotMob positions (one FotMob squad request per team, matched to ESPN by birth date, then name, and one league table per season). A player FotMob lacks, or whose FotMob positions the formation does not have, asks for the roles of his own ESPN starts, latest first. A place keeps whoever started more of his last 5 squads, then the player for whom that position comes earlier, then the season's starts, then the more recent start. Without FotMob, places go by ESPN's position codes, and a status line says so; a forward who also plays wide can then be seated wide and a winger left out.
* **What a game reads.** `TeamRoster.extra["lineup"]` carries `shape` and, for each starter, `line` (`GK`, `DF`, `MF`, `FW`), `role` (FotMob's `RB`, `CDM`, `RW`…) and `side` (`L`, `C`, `R`).
* **Roles and formations.** `fetch` gives every soccer player a `role` (`GK RB CB LB RWB LWB CDM CM CAM RM LM RW LW ST`): a starter has the role of his place, anyone else his FotMob position, else the role of his latest start, else his squad group's (`GK`, `CB`, `CM` or `ST`). Every team with a lineup gets an `extra["formation"]`, the lineup's shape (three lines, such as `"4-3-3"`). Both can be edited before `patch`, and a game reads the roster's own, not the lineup's. A rosters file fetched before roles and formations still patches: a team with no formation but a saved lineup uses the lineup's shape, and a player with no role takes the one his lineup code gives.
* **An edited order.** With `order_as_given`, a team with a formation has its first eleven cut by index into the lines of the formation the game writes: the first goalkeeper listed is in goal, then come the defenders, the midfielders and the forwards in the order given, whatever their positions, so a player moved out of his line plays where he was put. Each line is then seated on its places by role: first by how wide the place is (a full back takes the touchline place on his side), then by depth (a deeper role sits deeper).
* **What a game writes.** A patcher's `writes_formation` says whether `patch` writes each team's formation, and `formations` lists the shapes it can write. Every soccer game writes one, the nearest it has to the team's: the one with the smallest total difference in players per line, then the nearest number of defenders (a 5-4-1 stays a back five where there is no 5-4-1), then the first listed; the soccer rows of [What each game requires](#what-each-game-requires) say how.

### National teams in the free slots

A cartridge holds more teams than a club league fills, and `patch --fill-nations` puts today's best national teams in the slots the slot map leaves out, instead of the 1990s originals (`--blank-unused` empties them instead; the two exclude each other, except on `pes2013-ps2`, where `--blank-unused` then blanks the clubs). The order is the FIFA men's world ranking as FotMob serves it, fetched once a day into the cache. When FotMob cannot be reached, a snapshot packaged with the library is used, and a status line gives its date.

Each ranked nation is found among ESPN's national teams (league 2021) by name, then by FIFA code against ESPN's abbreviation (only a code no other ESPN team shares). A nation goes into its own cartridge slot when that slot is free, and the others fill the free slots in the game's order, until they run out. A nation ESPN has no squad for is skipped with a status line, and the next one takes its place. Only games whose patcher has `supports_nation_fill` take the flag; `sports.nationals.fetch_top_nations` is the same step for library callers, its result merged into the league's rosters before `patch`.

### European clubs in the free slots

`patch --fill-clubs` puts today's best European clubs in the club slots the leagues leave, with their current squads, lineups, names, crests and kits (`pes2013-ps2` only). The order is UEFA's men's club coefficient ranking from comp.uefa.com, fetched once a day into the cache; when UEFA cannot be reached, a snapshot packaged with the library (the 2026-11-05 ranking, top 200) is used, with a status line. `--fill-clubs=champions` takes the clubs of this season's Champions League (ESPN's `uefa.champions` teams) first, by coefficient, then the rest, and makes them the Champions League mode's own (next section).

### The Copa Libertadores and the Champions League

`pes2013-ps2` only. The disc's two club competitions keep 2012's clubs; these two switches give them this season's.

`patch --libertadores` replaces the Copa Libertadores mode's 38 clubs (slots `2000`-`2037` in a slot map: rows 237-274 of every overlay's team table) with this season's participants: the group stage's 32 (ESPN's standings, group by group), then the 6 qualifiers that played the most of the competition's matches. Each gets its name and code in every language (the 38 rows' strings are laid anew over the room they share, so a long name is cut only when the whole set would not fit), its country (the low half of the row's third word: its players' most common nationality), its ESPN crest (crests 130-167 of the emblem atlases), its kits (entry 54 part 8: plain kits in its colours; the disc's were licensed textures), its formation (entry 53 part 6) and its squad from its own league (ESPN's `defaultLeague`; Boca Juniors, whose default is a cup, from the Copa), with stats and lineup, in `0_TEXT.AFS` entries 49 and 48: the club's own 23-25 records take its players, each written as a club player is (abilities, position, nationality, age, commentary name, look), with his own shirt number (entries 48/49 part 2, number - 1 per place; a number taken twice gives the second man the lowest free one); a record the club no longer needs is blanked. The mode's Competition draws 32 of the 38 at random (or the player places them); Exhibition offers all 38. 2012's three Mexican rows are ordinary rows to the game and take South American clubs. Checked in PCSX2: Exhibition and Competition list the 2026 clubs with their crests, Boca Juniors v Bolívar and Flamengo v Lanús show ESPN's squads, numbers and abilities, and a Competition draw reaches kick-off.

`--fill-clubs=champions` also makes the Champions League mode's own tables this season's: its "UEFA Champions League" picker group (rows 326-343: each row now a copy of its club's whole team-table entry, so name, code and crest follow), the boot file's pairing of those rows with their clubs' rows (18 `{u32 row, u32 club row}`; the mode reads a row's squad through it), and the Competition's Random pool (33 team rows in `select.ovl`, `OVER.AFS` entry 59): the participants in the club slots 0-125, best coefficient first, then the disc's own until there are 33. Random picks its 32 from that pool and lays them into the game's 8 groups of 4 by seeding; the 2024 league phase of 36 clubs in one table is not something the mode can play, so the 32 best-ranked participants the disc holds are what it draws. Each of them is a club slot with its current squad (a club of the five licensed leagues from its league patch, any other from the fill, Benfica, PSV, Club Brugge or Galatasaray among them). The picker rows show the first 18; every other participant is in its league group or "Other leagues A/B". Checked in PCSX2: Competition > Random draws the 2026-27 participants (Bayern, Arsenal, Real Madrid, PSG, Inter, Barcelona, City, Liverpool, ... Slavia Prague, Slovan Bratislava, Lens, Como), and a Competition match reaches kick-off and plays, from Random and from the picker (Real Madrid v Bayern Munich with their ESPN squads). Without `champions` the three tables keep the disc's clubs, as before.

Each club's ESPN team comes from the snapshot, which pairs UEFA's ids with ESPN's; a club the snapshot does not pair is matched by name among the ESPN teams of its own country only (so Dinamo Zagreb never becomes Dinamo Moscow). Squads and lineups come from the club's own ESPN league. The league's own clubs are never placed twice, and a club ESPN has no team or squad for is skipped with a status line, the next one taking its place. With `--fill-nations` too, the clubs are placed first and the nations fill the national rows. `sports.clubs.fetch_top_clubs` is the same step for library callers, gated by the patcher's `supports_club_fill`.

### Other hockey leagues

The four hockey games (`nhl94-genesis`, `nhl94-snes`, `nhl05-ps2`, `nhl07-psp`) take their clubs from another league, or several, instead of the NHL: `fetch --provider ahl`, `--provider liiga`, `--provider liiga,shl`. Each club plays as itself, with its own name, abbreviation, arena, logo, roster, photos and season stats, and today's NHL (from ESPN) fills the slots left. Every player's ratings rank against his own league, so the Liiga's leading scorer plays like the NHL's. `--season` is the year the season ends, as ESPN numbers it, for every league: `--season 2027` is 2026-27 in the NHL, the AHL and the Liiga alike.

| Provider | League | Source |
| --- | --- | --- |
| `ahl` | American Hockey League | HockeyTech, the feed the AHL's site reads |
| `liiga` | Liiga (Finland) | liiga.fi's own API (its teams list lags a season, so the clubs come from the season's games) |
| `shl` | SHL (Sweden), current season only | shl.se's own API; logos from TheSportsDB, as the SHL's are SVG |
| `ohl`, `whl`, `qmjhl`, `echl` | the CHL's three leagues and the ECHL | HockeyTech, as the AHL (not yet checked in an emulator) |

An AHL club takes its NHL parent club's slot (the Marlies Toronto's, the Checkers Florida's). Every other league's clubs take the slots in order, league by league as named and by name within one. More clubs than the game has slots stops the patch with the clubs left out named. The Liiga and the SHL have no line positions for most forwards: a third of each club's forwards play centre (the most faceoffs a game in the Liiga, the most assists in the SHL and for HockeyTech's "F"), the rest the wing their stick suits. Liiga and SHL clubs go by their name where a game shows a city (two share Tampere, two Helsinki); AHL clubs by their city, or by their nickname where the city is too long. No league sends colours: each club's are read off its logo (needs the `images` extra).

In the 16-bit games a club gets its city, nickname, arena and abbreviation, its logo on the menus and at centre ice, and banners and uniforms in its logo's colours. In NHL 2005 and NHL 07 it gets its names in the team tables and the front end's strings, its crest on the menus and at centre ice, and its two jerseys drawn on Detroit's (the cleanest on the disc, nothing written down the front) in its logo's main colour with its crest.

Checked in emulators (mednafen for the 16-bit games, PPSSPP for NHL 07, PCSX2 for NHL 2005) with 10 or more clubs of each of the AHL, the Liiga and the SHL: logos, names, rosters, photos and in-game uniforms.

### Other baseball leagues

The three baseball games (`kgj-mlb-snes`, `kgj-wr-snes`, `mvp-psp`) take their clubs from another league, or several, instead of MLB: `fetch --provider aaa`, `--provider npb`, `--provider npb,lmb`. Each club plays as itself, with its own name, abbreviation, logo, roster and season stats, and today's MLB (from ESPN) fills the slots left. Ratings rank every player against all the clubs fetched. `--season` is the year the season is played in, as for MLB.

| Provider | League | Source |
| --- | --- | --- |
| `aaa` | Triple-A (International and Pacific Coast Leagues) | MLB's StatsAPI |
| `lmb` | Liga Mexicana de Beisbol | MLB's StatsAPI |
| `npb` | Nippon Professional Baseball (Japan) | npb.jp's English pages |
| `aa`, `a+`, `a` | Double-A, High-A, Single-A | MLB's StatsAPI, as Triple-A |

A minor-league club takes its MLB parent club's slot (Toledo Detroit's, Tacoma Seattle's). The LMB's and NPB's clubs take the slots in order, league by league as named and by name within one; MLB clubs keep the rest, and in Winning Run the two All-Star slots take no club. Clubs that do not fit are left out, the last named league's last by name first, and the patch names them (`npb,lmb` is 32 clubs for 30 slots: Tigres de Quintana Roo and Toros de Tijuana stay out). A club plays by its slot's league rule (the DH in an American League slot) and in its slot's division. A squad is everyone who played for the club in the season. NPB's pages give no fielding positions and no games started: a pitcher averaging three innings a game starts, an infielder's position follows his power (the most home runs a plate appearance at first base, then third, short, second) and the outfielders with the most steals a game play centre; NPB clubs go by their owner's name (Yomiuri Giants, SoftBank Hawks) and have no batting splits (the season line stands for both). No league here has a recent batting order, so each club bats by the patchers' own order.

In Ken Griffey Jr. Presents MLB a club gets its city, nickname and abbreviation, its logo, and uniforms in its logo's colours (needs the `images` extra); names longer than the cartridge's tables hold are cut, another league's first (the LMB's to eight letters). In Winning Run it gets its nickname, abbreviation, VS-screen wordmarks and spinning coin; uniforms stay the cartridge's. In MVP Baseball it gets its location, nickname and abbreviation in the disc's team table (cut to the disc's longest, 13 and 12 letters, in plain letters) and in the game's own text (the scoreboard, the in-game banners and the menus' lists), its crest on team select and its players' head shots, and uniforms in its logo's colour (needs the `images` extra, not with `--no-logos`): the Angels' home and road uniforms, wordmark painted out, with its nickname across the chest, its initial on the cap and helmets and its slot's number font in its colour, in every uniform its slot has (the road one for the road uniform, the home one for the rest), and the same on team select's uniform pictures. Its ballpark stays the slot's MLB club's.

Checked in emulators (mednafen for the SNES games, PPSSPP for MVP Baseball) with 10 or more clubs of each league: logos, names, rosters and, in Griffey, in-game uniforms.

## Library

Everything the CLI does is a call on a `Patcher`. `list_patchers()` describes what is
registered without instantiating anything:

```python
from retro_roster_patcher import list_patchers

for info in list_patchers():
    print(info.game_id, info.platform, info.sport, info.providers)
```

`get_patcher(game_id)` returns the class; you construct it. The four methods are
`analyze_rom`, `fetch`, `map_rosters` and `patch`, in that order — `fetch` and `map_rosters`
are split from `patch` so a caller can preview, cache or edit between them without repeating
the network step. The block below is not executed by the test suite: it needs a provider and
a ROM.

```python no-run
from pathlib import Path

from retro_roster_patcher import RetroRosterError, get_patcher

patcher = get_patcher("nhl94-genesis")(
    cache_dir=Path("~/.cache/retro-roster-patcher").expanduser(),
    provider="nhl",
)
try:
    data = patcher.fetch(season=2025)
    rosters = patcher.map_rosters(data)
    result = patcher.patch(
        rom_path=Path("nhl94.bin"),
        output_path=Path("nhl94-2025.bin"),
        rosters=rosters,
    )
except RetroRosterError as exc:
    raise SystemExit(f"{type(exc).__name__}: {exc}") from exc

print(result.output_path, result.teams_patched, result.players_patched)
```

`RetroRosterError` heads the hierarchy, so one `except` catches everything this library
reports, including the filesystem errors it converts at its boundaries. Catch a subclass
when you want to react differently: `RomError`, `ApiError`, `MappingError`,
`CapabilityError`, `StorageError`, `MissingAssetError`. Constructors take optional
`on_status` and `on_partial` callbacks and `fetch`/`patch` take `on_progress`; the CLI wires
those to the events below.

`league_data_to_dict` and `league_data_from_dict` are the round trip behind
`fetch --out` / `patch --rosters`, so a consumer can hold rosters in its own store.

A game whose patcher has `supports_kits` takes a `kits` option on `patch`: absent or `True`
draws every mapped team's home and away kits from its colours (`default_kits`: plain kits in
the provider's two team colours), `False` keeps the ROM's, and a dict
`{slot: {"home": kit, "away": kit}}` overrides a slot, where a kit is a `KitSpec`, its dict,
`{"image": png}` (a picture of the kit, bytes or a path; a game that cannot take the picture
reads a `KitSpec` off it with `kit_from_image`), `{"template": n}` (one of the game's own
jersey designs, listed by the patcher's `kit_templates`) or `None` for the default.
`render_kit` draws a `KitSpec` as a PNG to preview it. `slot_groups` (name, first slot, count),
`supports_nationals` and `national_slot_base` describe a game's slot layout for a picker.
`max_leagues` says how many leagues one patch takes, the k-th filling the k-th group: 1 by
default and for `we2002`, whose two groups (Master League, national only) are one run of
slots; 5 for `pes2013-ps2`, one per named league (a league in "Other" would get no league
name or icon).

### Root exports

`from retro_roster_patcher import ...`

- Errors: `RetroRosterError`, `ApiError`, `CapabilityError`, `MappingError`,
  `MissingAssetError`, `RomError`, `StorageError`
- Registry: `Patcher`, `PatcherInfo`, `get_patcher`, `list_patchers`, `register`
- Game-side models: `MappedRosters`, `PatchResult`, `RomInfo`, `RomSlot`, `SlotMapping`
- Sports models: `League`, `LeagueData`, `Player`, `PlayerStats`, `Team`, `TeamRoster`
- Serialisation: `league_data_from_dict`, `league_data_to_dict`
- Finding a ROM on disk: `RomFinder`, `RomFinderConfig`, `RomFinderResult`
- Kits: `KitSpec`, `KitTemplate`, `PATTERNS`, `default_kits`, `kit_from_image`, `render_kit`
- Also: `Transport`, `__version__`

`from retro_roster_patcher.sports import ...`

- Clients: `EspnClient`, `FotmobClient`, `NhlApiClient`, `Transport`, `team_colors`
- Filling gaps: `fill_headshots`
- Models: `League`, `LeagueData`, `Player`, `PlayerStats`, `Team`, `TeamRoster`

## The `--json` protocol

With `--json`, stdout carries protocol and nothing else: one JSON object per line, flushed
per line. Human logs and progress go to stderr. This is the surface the pygame launcher and
the Flutter bridge code against.

### Events

Every line has an `event` key.

| `event` | Other keys | Emitted |
| --- | --- | --- |
| `status` | `msg` | when a step begins |
| `progress` | `pct` (0.0-1.0), `msg` | during a fetch or a patch |
| `partial` | `data` | for an intermediate payload worth rendering before the end |
| `result` | `ok` (always true), `kind`, plus the payload's own keys | on success, as the last line |
| `error` | `type` (the exception class name), `msg` | on failure, as the last line |

```json
{"event":"status","msg":"Fetching NHL teams..."}
{"event":"progress","pct":0.42,"msg":"Fetching Boston Bruins..."}
{"kind":"patch","output_path":"nhl94-2025.bin","teams_patched":26,"players_patched":598,"event":"result","ok":true}
```

Guarantees a consumer may rely on:

- Exactly one terminal line per run, `result` or `error`, and nothing after it.
- `status`, `progress` and `partial` appear zero or more times, only before the terminal
  line. `list` and `analyze` emit the terminal line alone.
- `pct` is clamped to `[0.0, 1.0]` and restarts at 0 for each phase, so it is not monotone
  across a whole `patch --season` run — that run fetches and then writes.
- `result` sets `event` and `ok` last, so a payload carrying keys of those names cannot
  overwrite the two a consumer parses on.
- `fetch` without `--out` emits the entire rosters payload as a `partial` before its
  `result`, because there is no file to point at.

### Result payloads

The `kind` key says which payload a `result` carries.

| `kind` | Verb | Payload keys |
| --- | --- | --- |
| `patchers` | `list` | `patchers[]`, each `game_id`, `platform`, `sport`, `requires_slot_mapping`, `providers[]` |
| `rom_info` | `analyze` | `matches[]`, each `path`, `size`, `game_id`, `is_valid`, `slots[]`, `extra` |
| `rosters` | `fetch` | `league`, `season`, `teams`, `players`, `output_path` |
| `patch` | `patch` | `output_path`, `teams_patched`, `players_patched` |
| `images` | `images` | `paths[]`, the PNG files written |

### Exit codes

| Exit | Meaning | On the stream |
| --- | --- | --- |
| `0` | success | a `result` line |
| `1` | a typed error, an interrupt, or a bug in this library | an `error` line |
| `2` | usage error | an `error` line, unless argparse rejected the argv itself |

A consumer that only reads the exit code still learns whether to look at stdout. Two edges
are worth knowing. When argparse rejects the argv — an unknown verb, a missing required flag
— it prints usage as plain text on stderr and exits 2 without writing any JSON, because no
renderer has been chosen yet. And an untyped exception is a bug in this project rather than
something you can act on: the `error` line is written and then the exception is re-raised
unchanged, so a Python traceback follows on stderr and the exit status is CPython's.

## How a player becomes a number

None of these games stores a rating anyone published. Every number below is this project's
own arithmetic over a provider's season totals, and the three do it differently. Some
attributes are measured; several are estimated from position and age, because no feed
publishes them at all.

### WE2002: ranked against the league, on the disc's own spread

Sixteen abilities per player (the fifteen bars and reflexes), each stored 0-7 and shown 12-19.
Each ranks one to three of the player's stats against his group (keepers, defenders,
midfielders, forwards) in the *whole fetched league*, and takes the value at that rank of the
disc's own 1,449 national players of the group: the league's best forward gets the offensive
of the disc's best, its typical one the disc's typical. Counts are per game, pulled toward
the group's rate by 10 games; shares (save %, goals per shot, accurate crosses) by their
attempts.

| Ability | From |
| --- | --- |
| Offensive | goals + 0.7 x assists + 0.3 x shots on target |
| Defensive | tackles, interceptions and blocks; tackles won per tackle. Keepers: goals conceded, clean sheets |
| Body balance | fouls drawn, height (duels won when a provider has them) |
| Stamina | minutes per game |
| Speed | youth, attacking output |
| Acceleration | youth, shortness |
| Pass accuracy | pass %, long-ball % |
| Shoot power | shots |
| Shoot accuracy | goals per shot, shots on target per shot |
| Jump | height. Keepers: height, save % |
| Heading | headed goals |
| Technique | pass %, passes (dribble % when a provider has it) |
| Dribble | fouls drawn (dribbles when a provider has them) |
| Curve | crosses, cross accuracy, free-kick goals |
| Aggression | fouls + 2 x yellow + 5 x red |
| Reflexes | interceptions, share of games started. Keepers: save % |

So a top value means top *of the league you fetched*. A stat the provider did not supply
(`PlayerStats.unsupplied`: ESPN sends no duels or dribbles, FotMob only goals and assists) is
left out rather than ranked as a zero, and an ability none of whose stats the player has is
the group's median on the disc. Abilities with no real source: no feed measures pace, so speed
ranks youth with attacking output and acceleration youth with shortness. Body balance and
dribble rank fouls drawn (and height for body balance) where ESPN has no duels or dribbles, and
jump ranks height.

Preferred foot comes from shots taken with each foot (10 or more): the weaker foot taking 40%
of them makes him two-footed. Outside (byte 3 bit 7, the last line of the game's ability editor,
"can" on every retail player) has no source and stays "can": without it a player loses the
turning first touch on his preferred foot's side. The four bits the community editor leaves
unnamed are kept from the record each player replaces: the top bits of the game's 4-bit
position, hair colour and beard fields, and byte 5 bit 5, a squad quota flag (with 4 or more
flagged players the CPU's automatic line-up keeps flagged reserves out of the first 16) that
no retail player has. Not identified: what real fact that quota flag stood for.

### NHL94 (Genesis and SNES): ranked onto the cartridge's own spread, 0-6

The two cartridges carry the same player records. Each rating ranks one or two of the
player's stats against his group (forwards, defencemen, goalies) among every player fetched,
and takes the value at that rank of the cartridge's own spread of that rating, so a patched
roster keeps the game's distribution. Counting stats rank per game, pulled toward the
group's rate by 20 games; a rating none of whose stats the line has keeps the position
default.

| Attribute | From |
| --- | --- |
| Shot power | shots |
| Shot accuracy | goals over shots |
| Stick handling | goals |
| Pass accuracy | assists |
| Offensive awareness | points |
| Defensive awareness | plus/minus and blocked shots |
| Checking | hits (size with `--provider nhl`) |
| Endurance | ice time |
| Speed, agility | points, with youth (speed) or lightness (agility) |
| Shot bias (the nibble editors call roughness: the CPU's shoot-or-pass lean) | goals minus assists |
| Aggression | penalty minutes |
| Fighting (bits 1-3 of the hand nibble) | fights and penalty minutes (penalty minutes alone with `--provider nhl`) |
| Goalie defensive awareness | save % |
| Goalie agility, glove zones | goals against and saves |
| Goalie stick zones | save % and saves |
| Goalie puck control | saves |
| Goalie speed | save % and wins |

The cartridge's own ratings follow its players' 1992-93 seasons this way (shot bias goals
minus assists, fighting its enforcers, a goalie's ratings his save % and how much he
played), so a goalie's saves and wins rank as season totals. No screen or editor names
fighting: it is named for the cartridge's values, its enforcers' the highest. NHL 94 has no
fights. The Genesis game reads it when a check injures a player (a checker rated 6 puts him
out for the game, one rated 0 or 1 for the period, and in between for the game only if the
injured player's own is odd); the SNES game copies it and never reads it (an injury there is
for the game on a random draw). Weight class is `(pounds - 140) // 8`, clamped to 0-14.

### NBA Live 95: ranked against the league, on the cartridge's own spread

Sixteen ratings and a stamina byte, each ranked within the player's group (guards, forwards,
centres) across every team fetched. The rating is the value at the same rank of the
cartridge's own 1994 spread of it, so the league's best passer gets the passing of the
cartridge's best guard and its typical one the typical guard's. Counting stats rank per game,
pulled toward the group's rate by 20 games; percentages are pulled toward the group's by 100
field goals, 50 threes or 20 free throws.

| Rating | Ranks |
| --- | --- |
| Field goals | field-goal % and points |
| Three-point | three-point % and threes made |
| Free throw | free-throw % |
| Dunking | blocks and free throws attempted |
| Stealing, blocks, passing | steals, blocks, assists |
| Offensive, defensive rebounding | offensive, defensive rebounds |
| Offensive awareness | points |
| Defensive awareness | steals, blocks and defensive rebounds |
| Speed | lightness and assists |
| Quickness | assists and steals |
| Jumping | blocks and offensive rebounds |
| Dribbling | assists and assists per turnover |
| Strength | rebounds and weight |
| Stamina (byte 0x2A) | minutes |
| Shooting range (byte 0x3F) | three-point attempts |

ESPN times nobody's speed or jump, so those pairings are the stats that rank the cartridge's
own 1993-94 season lines closest to its ratings. A rating whose stats a partial line lacks
keeps the group's median, and a player with no line gets the medians throughout.

The game plays bytes derived from the ratings rather than the ratings, and the writer
derives them as the cartridge does: the fatigue rate from stamina (byte 0x40), a reaction
delay from each awareness (0x41, 0x42), a step from speed and quickness (0x43, 0x44), and the
shooting range past which a shot takes the three-point rating (0x3F). Speed, jumping,
dribbling and strength are shown on the ratings screens but read by nothing in play.

Season mode simulates a game from each player's season line, and byte 0x3E says whose:
under 12 it is a row of the cartridge's twelve stand-in records (a starter's and a
reserve's 1993-94 line for each position, which its own rookies and injured players
point at). A player with games is simulated from his own line; one without takes his
position's stand-in, because the simulation divides by games played and the cartridge
halts on a division by zero.

Not identified: bytes 0x3B, 0x3C and 0x3D of the player record, and what 0x3E holds from
12 up. No code reads them in play, in the simulation or on any screen, so 0x3B-0x3D stay
as the record has them and 0x3E takes the stamina (`models.py` lists what each holds on
the cartridge).

Height is ESPN's in inches, a position default (6'2" at point guard through 6'11" at centre)
only when it sends none; weight is ESPN's, and experience is ESPN's years in the league.

In short: WE2002 and NBA Live 95 grade on a curve, NHL94 against absolute yardsticks, and
in all three the physical attributes are estimates rather than measurements.

## Limits

- **Past seasons are not historical squads, except on the `nhl` provider.** ESPN's roster
  endpoints take no season parameter at all; they serve the current squad. `--season 2003`
  against ESPN therefore returns today's players labelled 2003, and reports success. For
  `nhl94-genesis`, `--provider nhl` is the real answer: the NHL API serves squads back to
  1993. For `we2002` and `nbalive95-genesis` there is no second provider, so a past season is
  a present squad with a past label. (Per-player soccer *statistics* are fetched per season
  and are genuinely that season's, as are NBA team leaders; only the squad list is current.)
- **Four patchers, three sports.** A fifth is a `Patcher` subclass and a `@register` line;
  see below.
- **No ROMs, no ISOs, no dumps.** You supply the image.
- **The community WE2002 English menu PPF is not redistributed.** See `--assets-dir`.

## Adding a game

A patcher is a `Patcher` subclass decorated with `@register`. Its package is imported from
`retro_roster_patcher/__init__.py`, at the bottom of the import block, so the decorator has
run by the time anyone calls `get_patcher`. The registry is an in-tree dict, not entry
points: every game here is first-party.

```python no-run
from retro_roster_patcher.core.patcher import Patcher
from retro_roster_patcher.core.registry import register


@register("mygame", platform="snes", sport="basketball", providers=("espn",))
class MyGamePatcher(Patcher):
    def analyze_rom(self, rom_path): ...
    def fetch(self, *, season, league_id=None, on_progress=None): ...
    def map_rosters(self, data, slot_mapping=None): ...
    def patch(self, *, rom_path, output_path, rosters, on_progress=None, **options): ...
```

`register`'s keyword arguments become the capability record `list` reports and the CLI
enforces. Set `requires_slot_mapping=True` if the ROM's team slots cannot be matched
automatically; `Patcher.check_slot_mapping` then rejects both a missing mapping and an
unwanted one.

A game that draws or measures players' faces shares a few helpers.
`core.headshots.load_headshot(cache_dir, url, transport)` returns a provider head shot
from `cache_dir/headshots`, downloading it once, or `None` (an error page is never
cached, and no failure raises). `core.skin.face_ita(png)` measures the face's skin as
its ITA angle (`None` when there is no face; needs Pillow), and `core.skin.tone(ita,
cuts)` cuts it into the game's own number of tones at the game's cut points, lightest
first; `kgj_mlb_snes.looks.SKIN_CUTS` are KGJ's six. `core.hair.hair_colour(png)` reads
the hair above the face as one of `black`, `dark_brown`, `brown`, `blond`, `red`,
`grey` or `bald`, and `core.beard.beard(png)` whether the lower face shows a beard.
`core.headshots.measure_faces(cache_dir, urls, transport, status)` runs all three over
a whole league's photos (by player id, each URL once, with status lines) and gives a
`Face(ita, hair, beard)` per player; `core.looks.pick(weights, key)` is the stable
weighted pick a game's `looks.py` dresses the rest with, and `core.looks.EAST_ASIAN`
the nationalities whose players two discs draw with a regional face of their own.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
mypy src tests
```

That test run reports `5 deselected`: `tests/test_packaging.py` asserts the import came from
an installed distribution, so it fails against the source tree by design. Running that file
on its own selects nothing and exits `5`. CI's `wheel` job selects it with `-m packaging`
after installing a built wheel.

`tests/test_readme.py` pins this file against the code: the flag table against the argument
parser, the exported names against `__all__`, the event and payload tables against the
renderer and the command handlers, the games table against the registry, and every Python
example against the interpreter. A claim here that stops being true fails the build.
