# Changelog

All notable changes to shotkit are documented here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versioning follows [SemVer](https://semver.org/).

## [Unreleased]

## [3.11.1] - 2026-12-22

Safety, and a lighter page on phones. No command changed.

### Security

- **A project someone sent you cannot run code of its own.** `sk validate`, `sk approve`,
  `sk deliver`, `sk setup` and `sk doctor` looked for Python modules in the folder you ran
  them from. A folder with a file such as `yaml.py` in it could run that file. Every
  version from 3.2.0 to 3.11.0 is affected, so update before you open a project from
  someone else.
- **The browser keeps its sandbox.** Stills and designed frames are drawn by the browser on
  your computer. When a first try failed, the tools tried again with the browser's sandbox
  turned off. They no longer do. In a container that cannot run the sandbox, turn it off
  for your own runs with `SHOTKIT_NO_SANDBOX=1`.
- **A file has to be what its name says.** `ffmpeg` goes by what is in a file, and some
  files are only a list of other files or addresses to open. The deck, the rough cut and
  `sk media` now hand it real pictures and clips only, and hold it to those formats. A
  percent sign in a folder's name no longer leads it to the folder beside it.
- **The live board never makes a path from a request.** It compares the request with the
  names in the run folder and follows only those.
- **The live board runs only its own scripts, and no other site can show it or its
  pictures.** The preview it serves has the same rules.
- **Exact versions of the two packages.** `sk setup` installs `pyyaml` and `jsonschema` from
  `tools/requirements.txt`: exact versions, each checked against its fingerprint,
  ready-built files only.
- The fal key is sent over https only, or to your own computer in a test. A frame that is a
  link to the run's own `.env` is never uploaded.
- `sk deliver --verify` does not unpack a deck past 4 GB.

### Changed

- On a phone the GitHub page loads 0.8 MB of pictures. It was 3.2 MB.
- A page you saved into the run folder, such as one from `sk preview --out`, shows no
  pictures when you open it through the live board. Open the file itself, or use
  `/preview.html` on the board, which is always the newest preview.

## [3.11.0] - 2026-12-22

A delivery that can be checked. Until now an export was made from whatever was newest, and
nothing tied the files you sent to the ones a person had approved. Clips had no approval
at all.

### Added

- **`sk approve output/ --by "Name" --what delivery`.** A person approves what ships: every
  picture in use, which a check has accepted, and every clip in use, which they have
  watched. Each is recorded by hash. Change, add or remove one and the approval ends.
- **`sk deliver output/`.** Makes the deck and the editor's files from the approved pictures
  and clips and nothing else, in `output/export/deliveries/<id>/`. Add `cut` or `stills`
  for those. It refuses, and says why, when nobody approved, when something changed since,
  or when a file came out incomplete. A finished delivery is never written over. Its deck
  leaves out the team's own notes: the critic's words, flags, and why a picture was picked.
- **`sk deliver --verify <folder>`.** Checks a delivery on any computer, without the
  project. It names a file that changed, went missing or was added.

`sk export` still makes drafts from an unfinished run, as before.

### Fixed

- A WebP frame shows in the deck, as a JPEG copy, when `ffmpeg` is installed. Before, its
  slide said the frame was still to make. Without `ffmpeg` the export now names it.
- The shot list calls a finished picture "Generated". Before, it always said "To generate".
- The deck no longer says "Exported by Shotkit" on its script sheet. The guide already said
  no such line is added.
- On Linux, a picture or clip with its extension in capitals, such as `shot_02.PNG`, is
  used. Before, the tools passed over it there and used an older one.
- A line held on screen across shots is one subtitle in `text.srt`, not one for each shot.
- The rough cut follows the plan's times when the shots are listed in another order, as the
  edit list already did.
- A shot planned as still to shoot is no longer called "To shoot" once its picture is there.
- Two approvals recorded in the same second keep their order, so the later one counts.

### Changed

- `sk validate` and `sk export` no longer warn about clips nobody checked once a delivery
  approval covers them.
- `sk validate` names a clip file that no shot uses, such as `shot_02 final.mov`, or a second
  clip beside the one in use.

## [3.10.2] - 2026-12-22

Review fixes. A check that should have failed could pass, an approval could outlive the
picture it was given for, and clips with a character in them could not be made.

### Fixed

- **`sk validate` fails a run with no `run.json`.** Before, it skipped the run check and
  passed, with `--require-accept` too. A misspelled option is now an error, not ignored,
  and the folder may come before or after the options.
- **An approval of the frames ends when a newer frame takes over.** Before, a frame made
  after the approval and never checked was shown and exported while the approval still
  held, and the deck still said "Approved".
- **Two pictures for one shot in one round is an error.** With `shot_02.png` beside
  `shot_02.jpg`, the check could read one and the board and the export use the other. Two
  folders for one round, `round-2` and `round-02`, count too.
- **A check has to have looked at the picture in use.** `sk validate` now fails a shot
  whose newest check names some other picture.
- **A stray prompt no longer pays for an accepted frame again.** `sk generate` skips a
  shot whose newest check accepted its frame, even when a later prompt file names it. Add
  `--replace` to make it again.
- **A frame made again in another format replaces the old file**, and no longer leaves both.
- **Clips with a character in them are made.** The prompt rules ask a clip to name its
  start frame under `# refs:`, and `sk generate` skipped every clip that did. It now starts
  the clip from that frame. It holds the clip back when the line names anything but the
  shot's own newest frame. A bridge may name the frames of the two shots it joins.

### Changed

- An approval also records the on-screen text and the brand lock, and ends when either
  changes. Moving text on the live board counts. An approval made before 3.10.2 is held
  only to what it recorded.
- `sk export` names every picture in use that no check accepted, and every clip it used.
  Clips have no check yet, and `sk validate` warns when a run has them.
- `sk validate` on a Canvas draft says it is a draft that still has to be planned, not a
  list of missing fields.
- `sk preview` says that its pictures are read from the folder, and that `--inline-images`
  makes one file that can be sent. The preview skill uses it for sharing.

## [3.10.1] - 2026-12-16

A security fix for run folders that come from someone else, and two fixes to the rough cut
and to frame approvals. Those two were on `main` from 6 December under the 3.10.0 number,
so a plugin installed before then did not get them. The new number is what makes the
plugin update.

### Security

- **The tools no longer write or clear anything through a link that leaves the run folder.**
  A run folder from someone else could hold a planted link, and dropping a photo, moving
  text, scanning or placing media, exporting, approving, drawing a design card or saving a
  board or a preview could then change files outside it. A folder that is a link out now
  stops the tool with one line, before anything is made. A link under the name of a file
  a tool makes is removed, and a real file is written in its place. A `text-overlays.json`
  or `run.json` that is a link out is left as it is, and the board says why the text did
  not move. A folder you made yourself has no such links. `--out` with a path of your own
  still goes where you send it.

### Fixed

- **The rough cut keeps a shot that has a clip and no still.** Before, `sk export cut`
  left that shot out. A shot is now left out only when it has neither, and the report
  names it.
- **An approval of the frames checks the pictures themselves.** It holds only while each
  picture is still the one its check looked at. If a picture was replaced or is missing,
  `sk validate` and the board say the approval no longer holds, and the frames cannot be
  approved until that shot is checked again. Before, only the written check was compared.

### Changed

- A critique with no `image_sha256`, which means one in the format from before 3.0,
  cannot back an approval of the frames. Check those frames again first. An approval of
  the plan is not affected.
- The README opens its examples with The Path, one real run from the brief to the cut,
  and the Canvas download points at the latest release.

## [3.10.0] - 2026-12-01

Sketch first: a long piece is sketched in pencil, shot by shot, before any frame is made,
and `sk generate` now sends a prompt's reference pictures. A 3.9.2 run folder works as it
is. What behaves differently is listed under Changed and Security.

### Added

- **Sketch first.** After the lock pictures, every shot of a long piece is sketched in
  pencil, with the lock pictures as references, so the same faces and places hold from
  panel to panel. Each sketch is checked, only the misses are remade, and each frame is
  then made from its approved sketch. Files: `prompts/sketches/round-N/`,
  `sketches/round-N/`, `critiques/sketches/round-N/`. Rules for the sketch prompt and
  its check: `skills/long-form-architect/references/sketches.md`. Tested on one 14-shot
  piece.
- **The board shows the sketches.** A sketch stands in for the frame until the frame
  arrives, each card says whether its sketch is to check, to remake or approved, and the
  shot's panel shows every sketch round with what its check said. Once frames exist,
  the Drawings switch shows each shot as its newest sketch. The next step for
  a long piece is now: lock pictures, sketches, the misses remade, the frames.
- **`sk generate` sends reference pictures.** A prompt's `# refs:` pictures are sent, in
  order, to a model that takes them. Each must be a picture inside the run folder, not
  hidden and not a link out of it; a shot whose pictures cannot all be sent is not sent.
  Before, such a shot was skipped.
- **`sk generate --sketches`** makes the sketch round.
- **`# params:` can set `resolution`**, such as `resolution=2k`, when the model lists
  that value. No other setting is taken from a prompt file.
- `flux-3` and `flux-3-edit` in `tools/fal-models.json`.

### Security

- **A download never writes through a planted link.** The temporary file a result is
  written to first is created new, so a link placed under its name in a shared run
  folder is not followed. This was true of frames and clips before 3.10 too.
- **The log is this folder's own file.** `generations.jsonl` that is a link is refused
  before anything is sent, and it is opened without following links.
- **Checks are this run's own files.** The board skips a critique that is hidden or a
  link out of the run folder, for frames as well as sketches.
- **A round folder that links to another folder in the run is refused,** so a sketch
  can never be written over a frame.
- **An open sketch request is never picked up as a frame,** and an older open request
  stays findable after the update.
- A sketch approved in an earlier round is not made again unless you add `--replace`.

### Changed

- A frame prompt with a `# refs:` line is now sent with its pictures to a model that takes
  them. Before, such a shot was held back.
- A `resolution` on a prompt's `# params:` line is now sent.
- A `frames`, `clips` or `sketches` round folder that links to another folder inside the
  run is now refused, as one that links out of the run already was.
- A long piece's next step after the lock pictures is "Sketch every shot". The board
  offers to skip it, and a piece that already has frames and no sketches keeps the old
  order: scene masters, then the rest.

## [3.9.2] - 2026-12-01

A security and safety pass over the tools, after an audit of 3.9.0 and two independent
reviews of the fixes. 3.9.1 was on `main` for a few hours and was never released. This
entry covers both. No format changes: a 3.9.0 run passes every check unchanged.

Three things behave differently:

- `sk generate --yes` stops when a plan holds more than 20 requests, until you raise
  `--max-jobs`.
- A request that was sent and never saved is picked up on the next run. To send that
  shot again instead, add `--resend`.
- A frame, clip or round folder that is a link to somewhere outside the run folder is
  no longer used. To keep a run on another disk, link the whole run folder.

### Security

- **The live board answers only at its own address.** `sk board --serve` refuses any
  request whose Host is not `127.0.0.1` or `localhost` on its own port, whatever kind of
  request it is. Before, a web page that pointed its own name at `127.0.0.1` could read
  the run folder and post frames, media and exports while the board was running. A
  tunnel or a forward under another host name or port is refused too.
- **One rule for which files belong to a run.** A picture, clip, prompt file, lock
  picture or brand lock is used only when it is a real file inside the run folder, with
  no hidden part in its path, and not reached through a link that leaves the folder.
  Anything else is treated as missing: it is not shown, embedded, exported, copied or
  uploaded. Before, a run folder from someone else could get a local file, or a hidden
  one such as `.env`, into a board, a preview or a deck that then got shared.
- **A plan names files by plain relative path only.** A brand lock, a lock picture, a
  listed frame or a thumb given as an address (such as `javascript:` or `http:`, however
  it is spelled), an absolute path or a path that leaves the folder is treated as
  missing. `sk validate` reports such a brand lock.
- **Only real photos and clips are copied from `media.json`.** A file is copied into the
  run only when its name, with links followed, and its first bytes both say it is a
  photo or a clip.
- **Nothing is written outside the run folder.** `sk generate`, a frame dropped on the
  live board and `sk media place` skip a round folder that is a link out of the folder,
  and say so, before anything is paid for or copied.
- **A page in the run folder is served sandboxed** by the live board, so it cannot call
  the board's write endpoints. Replies carry `X-Content-Type-Options: nosniff`.
- **Ids are checked before they become file names.** The preview and `sk design` keep
  only real shot ids, and the board keeps only real overlay ids. An id with a trailing
  line break no longer passes.
- **An overlay colour that is not a hex value** is not written into the preview.
- **The fal key stays with fal's queue.** An address in a reply or in the log is used
  with the key only when it is on the queue's host, for that request id, under that
  model. A request that carries the key follows no redirect. A result is fetched over
  https, follows a redirect only to https, and is not saved when it is over 1 GB.
  `sk generate` says where the key came from before it sends anything.
- **A cell in `shot-list.csv` that starts with `=`, `+`, `-` or `@`** is written as text,
  so a spreadsheet does not run it as a formula.
- **A font cache this tool did not write is ignored** by `sk design`. The cache may hold
  only its comment line and `@font-face` blocks with embedded font data.

### Fixed

- **`sk generate` does not send a shot twice on its own.** A status check that fails to
  connect, or that fal answers as busy, is tried again. A request that was sent and
  never saved stays open, and the next run of the same command asks fal for it by its id
  and saves it. The shot is sent again only when fal says the request failed, finished
  with an error or is unknown, or when you add `--resend`. A second run on a folder that
  is already generating is refused. Not covered: a submit whose own reply is lost has no
  id to ask for.
- **The log is opened before anything is sent.** If `generations.jsonl` cannot be
  written, nothing goes to fal. A line cut short by an earlier run no longer swallows
  the next one, and the `saved` line carries the request id.
- **A shot id that is in the plan twice** is sent once.
- **A result is written beside the frame and moved into place,** so a cut-off run does
  not leave half a picture where the board looks.
- **`--no-web-fonts` now holds on the live board,** on the preview it serves and on the
  stills it exports. Before, `--serve` ignored it.
- **A malformed request to the live board gets a plain refusal.** A bad path or a bad
  Content-Length used to end in a traceback, and one case left a thread waiting. A file
  in the run folder that stops the board being built is named in the terminal.
- **A plan that is not complete, or a file that cannot be read as text,** stops the
  preview with one line, not a traceback.
- **`sk export cut` gives up on a shot after ten minutes.** A file that was not the
  picture or clip its name said could keep ffmpeg running for good.
- **Reinstalling keeps `shotkit-tools/.env`** and leaves it readable by its owner only.
  The installer used to delete it with the old tools. Uninstalling says when a key file
  goes with them.
- **The secrets check reads long lines.** Key shapes are looked for in a line of any
  length, such as a minified file, and every match on a line is checked.

### Added

- **`sk generate --max-jobs N`.** With `--yes`, a run that would send more requests than
  the limit, 20 by default, sends nothing and says how many it would have sent. Without
  `--yes` the plan is shown as before, with the limit named.
- **`sk generate --resend`.** Gives up on a request an earlier run sent and never saved,
  writes that to the log, and sends the shot again. fal may bill both.
- **`sk export --no-web-fonts` and `sk design --no-web-fonts`.**

### Changed

- **How the repository is kept.** `main` takes changes only through a pull request with
  the checks passing. Dependabot alerts, private vulnerability reports and GitHub code
  scanning are on, and Dependabot proposes updates to the pinned actions. The workflow's
  actions are pinned to a commit, and `pyyaml` and `jsonschema` are held to their current
  major versions in CI and in `sk setup`. A CODEOWNERS file names the maintainer, and
  the bug form lists every part of Shotkit.
- **SECURITY.md** says how to report a problem in private, what the live board refuses,
  which files the tools treat as a run's own, and that Canvas ships separately from this
  repository.

## [3.9.0] - 2026-12-01

Long form, part 1: plan a trailer, a film or a scene in scenes, hold it with locks, and
record what every frame was checked against. Every format change is additive. A 3.8 run
passes every tool unchanged.

### Added

- **Long form: trailers, films and scenes.** A new skill, `long-form-architect`, plans a
  piece that runs minutes. It asks its questions first, one at a time. It writes the
  story in half a page and stops for a yes, then the sections, the scenes and the shot
  count and stops again, then the shot list. `/shotkit` sends a brief there when it
  names a trailer, a film, a scene or an episode, runs past about 90 seconds, or points
  at a script. See `docs/long-form.md`.
- **Scenes, locks and coverage in the plan.** `shots.json` version 1.3 adds `scenes`
  (one place, one hour, one light each), `locks` (one fixed sentence, and later one
  approved picture, for each person, place and prop that comes back), and per shot
  `scene`, `setup`, `lens_mm`, `locks`, `derives_from` and `speech`. Every field is
  optional. A 1.2 plan is a valid 1.3 plan.
- **Checks for a long plan.** `sk validate` checks that every shot's scene and locks
  exist, that coverage is made from a master in its own scene, that lenses stay inside
  the piece's set, and that a line on camera fits its shot. It warns about a scene with
  no master and an over-shoulder with no partner.
- **The board for a long piece.** Shots grouped by scene with the scene's hour, light
  and people. The camera position, lens and spoken line on each card. A Locks section
  with each lock's sentence and picture (`locks/<lock id>.png`). A next step that goes
  lock pictures, scene masters, the rest, then the check. A shot to film has its own
  status, To film, and no longer asks for a prompt.
- **Drawings and frames on one board.** A long shot keeps its drawing after its picture
  arrives. A Drawings switch shows every shot as it was planned, and switches back to
  what it became. A scene bar jumps to any scene.
- **Prompt rules for a long piece.** A shot that belongs to a scene is held by its locks
  and its scene, not by the series lock. `validate_prompts.py` checks that a still
  carries each named lock's sentence word for word or passes its picture, that a lock in
  a new state says the state, that the scene's light is carried or a frame of the scene
  is passed, and that a clip of a person starts from a still. New annotation `# refs:`
  lists the pictures passed with a prompt. New header `# Scenes:` makes a file a full
  pass for those scenes. Lock pictures have prompts in `prompts/locks/`, checked for
  their own sentence and the look. `copy-prompt.py` reads them. A sentence may wrap
  across lines. A lock's picture may sit at the path its `image` names. A picture that
  is no lock and no frame carries nothing, and neither do pictures listed for a
  generator that takes none. A clip may carry a line spoken on camera when a subtitle
  has the same words.
- **`generate.py` and a long piece.** It cannot send reference pictures yet, so it
  skips a still whose prompt lists pictures under `# refs:` and says why. A long piece
  is not made with it in this version.
- **The continuity check, recorded.** Critique format 1.2 adds `compared_to`: the lock
  pictures, the scene master and the neighbouring shots a frame was held against, each
  with its hash and whether it holds. A lock that does not hold needs a Continuity issue
  of major or blocking severity. `validate_provenance.py` fails an ACCEPT in a long
  piece that was not compared with its locks and its master, that was held against a
  lock picture or a master frame since replaced, or whose lock picture has changed
  since. A 1.1 critique is still valid.
- **A long piece on the start page.** An empty live board now offers three ways to
  begin: your own footage, a brief, or a trailer, film or scene.
- **Example:** `skills/long-form-architect/examples/the-orchard-three-scenes`, an
  invented piece in three scenes: 14 shots, 11 to film and 3 to generate. It ships its
  lock pictures, 14 stills in round 1 and 13 in round 2, and a review of every frame
  with the lock pictures it was compared with. The pictures were made by an outside
  image model; the example's README says how.
- **The board, for pictures made outside Shotkit.** A picture with no prompt on record
  counts as framed, not prompted. When such a frame is sent back, the next step is to
  make it again from the check, not to revise a prompt that does not exist. A shot to
  film that carries a stand-in still says so, and the last step counts how many
  accepted frames are stand-ins. A new frame dropped on a shot that was sent back goes
  to the next round. A piece that cuts between scenes gets one full scene head per
  scene and a short one each time it comes back.
- **The Markdown copy of a long piece** carries the scenes, the locks with their
  sentences, each shot's scene, setup, lens, locks and line, and what the latest check
  held the frame against.
- `sk validate` checks lock prompts when they are the only prompts. `sk doctor` lists
  `long-form-architect`. `validate_shots.py` warns about a `story_order` on some scenes
  only, and about a shot with no scene in a plan that has scenes.
- `validate_critique.py` takes one round's folder as well as a whole run.

### Fixed

- The Claude.ai guide and the code comments said five skills. There are seven.

## [3.8.0] - 2026-11-23

Everything since 3.7.0-rc.3, and the first final release with Canvas.

### Added

- **Sketch frames.** A shot with no frame and no clip is drawn as a storyboard panel from
  its own plan, on the board and on the client page, so a first run reads as a storyboard
  with no keys and no cost. Framing sets the subject's size, angle sets the horizon and
  perspective, motion is a camera mark in the brand accent, and a few words in the subject
  pick a figure, hands, a garment, a device, a mark or a setting. A designed frame draws
  its card kind. Missing shots say To shoot; optional bridges say Transition and show the
  two shots they join. Same plan, same drawing. Inline SVG, nothing loaded.
- **Plan from your own photos and clips.** A shot can point at one of the user's files
  (`source: own`) with why it was picked, what else was weighed, and the seconds of a clip
  it uses. Shots the folder does not have are `source: missing` and optional.
- **Measured flags on shots.** `flags` carry a level (weak, missing, optional, note), a
  short label and the measurement behind it. The board shows them on the card.
- **Optional generated transitions.** A zero-length optional shot with `source: generate`
  and its quote. The board shows it quoted and not run, and approved and made once its
  clip exists.
- **Board:** pick reasons, flags, missing pictures and quoted transitions; a swipe cue on
  the phone timeline; "Choose another take" when the check sends back the user's own media.
- **Canvas:** six built-in looks (Editorial, Bold Condensed, Kinetic Hook, Outline, Lower
  Third, Big Number) with eased motion, set in each brand's own colours and faces and
  picked for a brand that has no style yet; type styles from a frame or a sentence; the
  reel edit on the beat of your track; an end card from your photos; the logo from your
  website; 1080p cuts; a still that does not fit the cut sits on a blurred copy of itself
  instead of black bars.

### Changed

- **The deck, redesigned as a working document.** A cover in the brand's display face, a
  scene breakdown, a picture-and-script slide per shot (on screen, voiceover, picture in
  plain words, cut, notes, and a running-time bar), a script sheet on paper that prints,
  and the brand lock. Set in the brand lock's colours and typefaces with a mono face for
  labels. Every word is editable text, every slide has speaker notes with the full plan,
  and a shot with no frame gets a drawn panel. No internal ids reach a slide. The deck no
  longer needs a browser.

### Fixed

- The prompt check needs no prompt block for a shot on the user's own media.
- A board shows a media source folder by its name, never the path on the computer.
- Export: missing shots read To shoot in the shot list; zero-length optional shots stay out
  of the edit list.
- An empty frame takes the brand colour that reads best on the ground, so a palette whose
  ink is meant for light panels no longer leaves dark lines and text on a dark frame.
- A clip with no still shows its first picture on the card.
- A card's frame starts at the top of the card when its row has a taller card.

## [3.7.0-rc.3] - 2026-11-21

### Added

- **Add a brand from its website in Canvas.** Canvas reads the page and its
  stylesheets and saves a brand lock from what the site shows.
- **Plan a video from one sentence in Canvas chat.** Claude plans the shots from the
  brief and the brand lock. Nothing is generated.
- **Revise what the critic sent back.** One click writes new prompts for the shots
  it rejected; the next prices the new frames. Needs Claude Code.
- **Captions as plain type in Canvas.** `**Caption style:** type` in a brand lock sets
  the lines straight on the footage, with no box. See
  [Brand locks](docs/brand-lock-anatomy.md#caption-style-canvas).

### Fixed

- Add a brand and Plan a video work in the downloaded Canvas with a Claude key. In
  rc.2 they needed Claude Code, and the chat offered them anyway.
- The critic saves its verdicts to the run.
- Wide, vertical, feed and square cuts sit on the board in their real shapes.
- A cut fills every size with the clips. A wide clip no longer sits between bars in
  a square or vertical cut.
- A shot with only a clip shows it in the storyboard and takes pinned notes.
- A cut made in chat keeps the shape of its shots and can skip captions.
- The planner no longer asks for `sk memory`, which this plugin does not have.
- Canvas rejects malformed requests, reports upload errors and finishes a post
  render without `exiftool`.

### Changed

- **README.** Shorter and plainer. The demo keeps the Media Tsunami plan, check and
  rough cut, and adds the board with clips playing and a shot moved, and one cut in
  every size. Two real WhyStrohm runs are the examples, and the worked brand lock is
  based on whystrohm.com in place of the fictional coffee brand. The fictional
  roofing, coffee and software examples are gone from the README and the demo.

## [3.7.0-rc.2] - 2026-11-21

### Added

- **Canvas for Codex and other local MCP clients.** Read a storyboard by run
  and revise it against the current board version. See
  [Codex setup](README.md#use-canvas-from-codex).

### Changed

- **Canvas first run.** Added the release-asset download, checksum, example
  and Claude Console setup steps to the README.
- CI checks that VERSION and the Claude plugin manifests agree.

## [3.7.0-rc.1] - 2026-11-21

### Added

- **Open a run in Canvas.** `sk workspace` passes a Shotkit project or its
  `output/` directory to an explicitly configured local Canvas installation.
  It supports browser launch, local rules mode, isolated project discovery
  and a chosen port. See
  [the workspace setup](README.md#install).

### Fixed

- **A designed frame could come out in a different typeface from one draw to the next.**
  The page loaded the brand's font over the network on every draw, and a slow connection
  left it in a system font. The font is now fetched once and kept in `design/fonts.css`.
  The receipt records whether a frame was set in the brand's font.

### Changed

- **A new README demo.** The WhyStrohm project shows the home brief, chapter
  navigation, frame notes, shot reordering, wide and feed comparison, and the
  editable cut action.

## [3.6.0] - 2026-11-19

### Added

- **Designed frames.** `sk design output/` draws a frame in code from the brand lock, for
  a shot that shows interface, data or words: `lines`, `list`, `detail`, `action`,
  `notices`, `mark`, `stat` and `quote`. No model is involved. The colours and body type
  come from the brand lock, the panel sits where the shot's text is not, and
  `sk design output/ --check` draws them again and says if a picture changed, on the
  computer that drew them. A shot
  asks for one with `"source": {"type": "design", "card": "list"}`. Guide:
  `docs/designed-frames.md`.
- **The shoot and edit files.** `sk export output/ edit` writes a shot list in a crew's
  words (close-up, eye level, push in), every on-screen line as a timed subtitle file,
  and the cut as an edit decision list that Premiere, Resolve and Final Cut read.

### Changed

- **The README demo has two more beats:** designed frames and export. It is 18 seconds.
- **The Brightdock example is drawn by `sk design`.** Its six frames come from
  `design/cards.json`, so anyone can redraw them and change them. It was built from
  hand-made screens before.

## [3.5.1] - 2026-11-19

### Fixed

- **A long file name cut off the note under it** in the board's media tray.

### Removed

- **The Harbor Roast example.** `examples/brightdock` is the one bundled example. The
  pictures in the own-media guide now come from it.

## [3.5.0] - 2026-11-19

### Added

- **Export.** `sk export output/` writes three files to `output/export/`: one image per
  shot with its on-screen text on it (the plan's size, and 4:5 for a tall plan, plus a
  zip), a PowerPoint deck with one slide per shot and real, editable text, and a rough
  cut that plays the shots in order with the text at its planned times. A live board
  has an **Export** button that makes each one and downloads it. Guide: `docs/export.md`.
- **One renderer for all of it.** The board draws one shot alone at
  `board.html?still=shot_01`. The export tool photographs that page, so a still, a slide
  and the rough cut carry the type the board shows.
- **A new bundled example.** `examples/brightdock`: a 20-second launch video for a
  fictional software product, made from the team's own screens. Six shots, all accepted.
  `sk board --example` opens it.
- **A deck from a plan alone.** With no frames yet, each slide shows the planned text on
  the brand's ground, so a concept can be presented before anything is generated.
- **`sk doctor` says what export can make** on this computer: which browser it found, and
  whether `ffmpeg` is there.
- **`extrabold`** as an on-screen text weight (800), between `bold` and `black`.

### Fixed

- **Type shrank to its smallest size on a large frame.** The bar under an emphasised
  phrase runs a little past its row, and the fit check counted that as too wide. On a
  small card it was under a pixel. In the open-shot panel it was not, so emphasised lines
  were drawn at 30% size there.
- **A check on your own photo could not pass.** A critique had to name a prompt to be
  HIGH confidence, and a supplied picture has none. A critique now names the picture
  with `media_ref`, and the prompt, generator and seed stay null.

### Changed

- The board's next step for a finished run points to Export.
- The README opens on install and three briefs to try. The pitch and the examples follow.
- The README demo is a new 12-second cut with a title for each step. The MP4 is 3.6 MB,
  down from 11.6 MB.

## [3.4.0] - 2026-11-19

### Added

- **A person's approval.** `sk approve output/ --by "Name"` records who approved the plan,
  when, and what, by hash. `--what frames` does the same for the accepted frames. Each
  approval is a new file in `output/approvals/`. `sk validate` and the board say when one
  no longer holds. It is a record, not a signature.

- **Start from your own photos and clips.** `sk media scan <folder> --out output/` lists
  every photo and clip, with thumbnails Claude looks at one by one before it plans.
  The plan puts each file on the shot it fits, marks what is missing as a gap, and
  `sk media place` copies each file to its shot. Originals are never moved or changed.
  Guide: `docs/own-media.md`.
- **Gaps and bridges.** A shot can say `source: generate`, with the reason. With a
  `start` and an `end` shot it is a bridge: `sk generate` sends the last frame of one
  shot and the first frame of the next to a video model that takes an end frame.
  Shots on your own media are never generated.
- **A media tray on the board.** Every file, what Claude saw in it, and the shot it is
  on. On a live board, drop photos and clips anywhere on the page to add them. A live
  board now starts on an empty folder.
- **Type that looks like the brand's.** Overlays take an `emphasis` (the words that carry
  the line, marked with a bar or set in the accent), a `kicker`, a `lockup` treatment
  for the brand name, a `plate` for busy frames and `case`. Short sentences break one
  per line. Overlays on the same side of a frame now stack and can no longer overlap.
  The board and the client preview draw the same thing.
- **Safe zones.** On a vertical frame the named positions keep type clear of an app's
  top bar, caption area and buttons. A switch on the board shows those areas, and
  `validate_shots.py` warns when a custom position falls in one.
- **Move the text.** On a live board, drag the text on an open shot. It is held inside
  the safe zone and the position is saved to `text-overlays.json`.
- **PDF.** The board's PDF button opens the client preview ready to print.
- **Hooks and a language pass.** `references/hooks-and-language.md` gives the planner
  six hook patterns and an eight-question pass over every line. `validate_shots.py`
  warns when a line is too long for its size.
- **Type pairings.** `brand-packs/type-pairings.md`: ten free pairings by what the
  brand is, for a brand with no typeface.
- **Installs as a Claude Code plugin.** `/plugin install shotkit --marketplace whystrohm/shotkit`.
  The plugin carries the tools, so nothing else is needed.
- The live board plays MOV, M4V and WebM clips as well as MP4, and answers a video
  player's range requests so a long clip can be scrubbed.
- **Sound in the plan.** `shots.json` takes an optional `project.audio`: a music mood,
  sound that runs under the film, and `clips_have_sound`. A shot can carry its own
  `sfx`. It is intent for the edit. Shotkit writes no audio files. Spoken lines stay in
  `vo` and on-screen text stays in `text-overlays.json`. Files without these fields are
  unchanged.
- **Where each part of the brief came from.** `run.json` takes an optional
  `brief_sources` map. Each item is tagged `given`, `suggested` or `to_confirm`, so you
  can see what you said, what Shotkit chose and what still needs a yes. The reply lists
  the last two.

### Changed

- **Point it at your site.** That is now the documented way to get a brand lock: put a
  site address, a brand book PDF or screenshots in the brief and `brand-lock-extractor`
  writes it. `_starter.md` is still used when a brief names no brand. `_template.md` is
  the manual route.
- `sk generate` keeps clips silent unless the plan sets `clips_have_sound` or the run is
  given `--sound`. Before this there was no way to ask for sound. `--sound` is for after
  the plan is written: `shots.json` is pinned by hash, so it is not edited to switch
  sound on.
- **The README says what leaves your computer.** Shotkit has no server and the tools
  send nothing. Claude receives what it reads, including thumbnails of your footage. A
  generation request goes to fal.ai only when you ask for one.
- The README no longer says Shotkit is not a video generator. It plans the shots and can
  make the frames and clips with your own key. It does not cut the film.

### Fixed

- **One install and one command on the README's first screen.** The plugin install and
  `/shotkit:shotkit` lead. The installer and the older-version steps sit under "Other
  ways to install". The "see a finished run" command no longer points at a path a plugin
  install does not create.
- **The docs agree on six skills.** Several files still said five, and one said four.
  `docs/claude-code-workflow.md` now covers the plugin and lists `shotkit` in its check.
- **The board's file list is closed by default.** It opens by itself when a file has
  changed or is missing. A frame or critique that `run.json` does not hash reads "Not
  tracked" in place of "Not pinned".
- **No type on the board is smaller than 11px.** That includes the framing label on a
  shot with no frame yet, which was 8px on a narrow card.
- **The open-shot panel keeps its Close button on a phone.** Under 520px the "Copy shot
  for LLM" button is hidden so Previous, Next and Close stay on screen.
- **The Harbor Roast example is checked on every change.** `validate_provenance.py` takes
  `--frames-optional`: a reviewed frame that is not in the folder is a warning, and a
  frame that is present but edited is still an error. The example ships JPEG copies of
  its frames, so it is checked with that flag.
- The docs no longer say a clip with sound always costs more. That is the model's rule.
- **On a phone** the board keeps each shot's subject line, and the timeline shows that it
  scrolls.
- The board's wordmark reads "Shotkit", and the version line says which Shotkit planned
  the run.
- The README says what the board does offline: it opens, and type falls back to system
  fonts.
- The roadmap no longer lists the PDF and the command line, which exist.
- **No sales message on what you make.** The board's footer no longer carries a contact
  line, and the client preview no longer names WhyStrohm.
- The board's selftest checks that the page's script parses, when `node` is installed.

### Removed

- `docs/assistant-feedback-direction.md`, an internal planning note.

## [3.3.0] - 2026-11-13

Shotkit can now make the frames and the clips, on fal.ai with your own key.

### Added

- **`sk generate`.** Sends a storyboard's prompts to fal.ai and saves each still to
  `frames/round-N/` and each clip to `clips/round-N/`. `--model` takes a generator name
  or any fal model id, and `--list` searches fal's models. Nothing is sent without
  `--yes`. It reads each model's published inputs, so a new fal model works without a
  change. Every request is logged to `generations.jsonl` with its fal request id.
  Python 3 only. Guide: `docs/generate-with-fal.md`.
- **Clips on the board.** A shot's clip plays under its frame.
- The README demo is an animated piece: the live board in a staged window, replaying a
  real run. The README itself is half its old length; the background moved to
  `docs/background.md`.

- **A secrets check.** `tools/validate_no_secrets.py` fails the build if a key, a
  token or a `.env` file is in the repo. `.env.example` shows where a key goes, and the
  live board never serves a hidden file.

### Fixed

- Type over a frame is scaled to fit and is never clipped, has a soft field behind it,
  and stacked lines no longer overlap. Status labels moved off the picture.
- A live board no longer replays its entrance or loses its place when it reloads.

### Changed

- A reviewed frame is never regenerated, by the board's drop or by `sk generate`.

## [3.2.0] - 2026-11-13

A first run now ends with a page open in the browser instead of five files and a chat
reply. One command runs the whole pipeline, and nothing has to be set up by hand.

### Added

- **The board.** `tools/board.py` renders `output/board.html`: a contact sheet and a
  timeline of every shot, the newest frame for each, the critic's verdicts with their
  fixes, every prompt with a copy button, the brand lock, and each file checked against
  the hash in `run.json`. It needs Python 3 and nothing else. `--open` opens it,
  `--serve` runs a live board that reloads as files change and saves a frame dropped on
  a shot to `frames/round-N/`, and `--example` opens a bundled finished run.
- **Copy for LLM.** The board copies the whole storyboard, one shot or the brand lock as
  Markdown.
- **`/shotkit`.** A sixth skill that runs the others in order from one line of brief,
  fills gaps with stated defaults and opens the board.
- **`tools/sk`.** One launcher for every tool: `sk board`, `sk preview`, `sk validate`,
  `sk copy`, `sk check`, `sk doctor`. It finds Python itself and gives the validators a
  private environment, so there is no `pip install` step.
- **A starter brand pack**, `brand-packs/_starter.md`, for briefs that name no brand.
- **A bundled finished run**, `examples/harbor-roast/`, with frames.

### Fixed

- The installer told users to run `pip install pyyaml jsonschema`, which fails on a
  Homebrew Python, and printed commands that start with `python`, which a stock Mac does
  not have. It now sets the validators up itself and prints `sk` commands.
- A brief with no brand was told to snapshot the blank template, which the snapshot
  check rejects. It now uses the starter pack and marks the run
  `brand_lock_configured: false`.
- `storyboard-architect` read every reference, template and example before writing a
  file. It now reads them only when a decision or a validator message calls for it.
- `storyboard-architect` ended in chat. It now opens the board when its files validate.

### Changed

- Every documented command uses `sk` in place of `python <tool>.py`. The tools still run
  directly with any Python that has `pyyaml` and `jsonschema`.
- `visual-prompt-forge` and `visual-asset-critic` re-render the board after each pass.

## [3.1.0] - 2026-09-26

The installed tools line up with every `SKILL.md`, the preview renders in the brand's own
fonts, the verdict gate counts every shot, and the skills share file formats with the other
WhyStrohm skills through `contracts/`.

An install from a git clone records the version on line 1 of `~/.claude/shotkit-tools/VERSION`
and the exact checkout on line 2.

### Added

- `contracts/`: the canonical schemas for files the WhyStrohm skills share through a `brand/`
  folder. First one: `voice-profile.v1.schema.json`, written by whystrohm-voice-extract and read
  by whystrohm-voice-scorer. `tools/validate_contracts.py` checks each schema and its example,
  and `--against <repo>` checks another repo's copy is byte-identical. `check.sh` runs it.
- `contracts/audit-findings.v1.schema.json` and `contracts/foundrkit-rules.v1.schema.json`,
  with examples.
- `storyboard-architect` Step 1b: reads `brand/audit-findings.json` from whystrohm-audit, when
  there is one, as a source for the pain beat and a candidate overlay line.
- `VERSION` at the repo root. `install.sh` writes it to `~/.claude/shotkit-tools/VERSION`, and
  `storyboard-architect` reads it for `run.json`'s `shotkit_version`.
- `NOTICE`, and a line in the README License section on the Shotkit and WhyStrohm names.
- `--no-web-fonts` on `tools/shots-to-html.py`.
- `# covers:` lines in prompt files, for a multi-shot sequence that renders several shots in
  one block.
- Optional `project.seed` in `shots.json` and `run.json`.
- `semibold` (600) in the overlay weight enum.
- 15-second timings in the beat frameworks and timing rules.
- `rack` in the shot-grammar motion table, so all eleven motion values are explained.
- Selftests for `validate_skills.py` and `validate_schemas.py`.

### Changed

- New `docs/images/demo.gif`, `docs/images/demo.mp4` and `docs/images/social-preview.png`, in
  the WhyStrohm film style, from one real Shotkit run. They show the v3 output tree.
- Every `SKILL.md` names the installed paths first, `~/.claude/shotkit-tools/` and
  `~/.claude/shotkit-brand-packs/`, with the repo paths after them.
- `tools/check.sh` runs from a clone or from `~/.claude/shotkit-tools/`, from any folder.
- `validate_skills.py`, `validate_schemas.py` and `validate_brand_lock.py --snapshots` look at
  the five shotkit skills only.
- `validate_provenance.py --require-accept` counts a shot with no critique as outstanding. Its
  summary line gives the shot count and how many were reviewed.
- The preview splits a brand-lock font value into a quoted family, a weight and a width, takes
  the mono font from the brand-lock, and links the brand fonts from Google Fonts with a system
  fallback. A dark brand's ground is its page background, as Rule 4 now says.
- Every adapter writes parameters on a `# params:` line under the block header.
  `validate_prompts.py` explains the old form when it sees it, and checks a shot's
  `environment_ref` or `lighting_ref` override in place of the series anchor.
  `copy-prompt.py --list` names params lines, fix notes and variant lines separately.
- Nano Banana moves to Gemini 3.1 Flash Image (Nano Banana 2), and its word ceiling goes from
  120 to 160 so the four verbatim series anchors leave room for the shot.
- `brand-packs/whystrohm.md` is version 2.0: dark ground `#07080A`, ink `#F6F5F2`, Signal
  `#E4552A`, Archivo and IBM Plex Mono, with the install film's motion and voice rules. The
  bundled examples stay on pack 1.0, the look their shots and frames were built on.
- `run.json` has one rule: everything except `rounds` is written once, and `rounds` is
  append-only.
- Narrower triggers for `storyboard-html-preview`, `visual-prompt-forge` and
  `storyboard-architect`.
- The README, docs, skills and examples describe the kit in plain statements. media-tsunami is
  described by what it writes, and brand-lock generation points at `brand-lock-extractor`.

### Removed

- The v0.1.0 explainer videos and the `shotkit-explainer` example storyboard. The README links
  the install film on whystrohm.com.
- `AUDIT-v2.md` and `.archive/`, internal notes.
- The source folder of the old demo media. The new demo media is rendered from
  WhyStrohm's own film source, and only the rendered files ship here.

## [3.0.0] - 2026-07-30

An audit trail you can check rather than one you have to trust.

Every input, prompt and reviewed frame is pinned by content hash, the output tree is addressed
by round and shot so concurrent work never lands on the same path, and the validators run
against a real project as well as against this repo.

**Breaking.** The output directory layout changed, and the layout is the public interface.

| Before | Now |
|---|---|
| `output/critique.json` | `output/critiques/round-{N}/{shot_id}.critique.json` |
| `output/prompts/{generator}.txt` | `output/prompts/round-{N}/{generator}.txt` |
| `output/prompts/revised-{generator}.txt` | `output/prompts/round-{N}/revised-{generator}.txt` |
| `output/generated/{shot_id}.png` | `output/frames/round-{N}/{shot_id}.png` |

Existing trees still read: the tools fall back to `generated/` and to a root `critique.json`,
and critique schema `1.0` documents still validate with a warning. Nothing auto-migrates.

### Upgrading from v2.0.0

Update the install with `git pull` and `./install.sh`. The validators install to
`~/.claude/shotkit-tools/` and need `pip install pyyaml jsonschema`. New runs write the new
layout. A v2.0.0 output tree stays where it is until you move it.

**What still reads as it is.**

- `tools/shots-to-html.py` finds frames in `generated/` and shows the verdict from a root
  `critique.json`. With no `run.json` it warns and prints "not recorded" for the run date.
- `tools/validate_prompts.py` reads flat `prompts/*.txt` when there are no `round-N/`
  directories. It warns that each header has no `# Run:` and no `# Round:` line.
- `tools/validate_critique.py` accepts a critique with `version` `1.0` and warns that it
  carries no run id, no round, and no hashes.

**What a v2.0.0 tree has to add.**

- `tools/validate_provenance.py` requires a `run.json`, so a tree with nothing pinned cannot
  pass a gate. It looks for frames under `frames/round-N/`, so move frames out of
  `generated/` to have them checked against their critiques.
- `tools/validate_shots.py` checks timing, gaps, overlaps, overlay references, and overlay
  colors against the brand-lock palette. It also requires a `critique_ref` on any
  `assets.generated` entry marked `accepted: true`. A v2.0.0 storyboard may need edits to pass.

**Moving a tree by hand.** Work in this order. Each hash has to be taken after its file stops
changing, so edit first and hash last.

1. Move each frame from `generated/{shot_id}.png` to `frames/round-N/{shot_id}.png`, where N is
   the round whose prompt file produced it. With no revision pass, that is round 1.
2. Move `prompts/{generator}.txt` to `prompts/round-1/` and `prompts/revised-{generator}.txt`
   to `prompts/round-2/`. Add `# Run: {run_id}` and `# Round: N` to each header now.
3. Fix `shots.json` until `validate_shots.py` passes. Repoint any `assets.generated` paths
   from `generated/` to `frames/round-N/`, and give each `accepted: true` entry a
   `critique_ref` or remove the flag.
4. Write `run.json` to `skills/storyboard-architect/templates/run.schema.json`. It needs a
   `run_id` (`YYYYMMDDTHHMMSSZ-` plus 8 hex characters, with the timestamp equal to
   `created_at`), `shotkit_version`, `project`, the SHA-256 of `shots.json`,
   `text-overlays.json`, and `brand-lock.snapshot.md`, and one `rounds` entry per prompt round
   with each prompt file's hash. `shasum -a 256` prints the hashes.
5. Move the critique. v2.0.0 wrote every review to the same `critique.json`, so it holds the
   last review only. Move it to `critiques/round-N/{shot_id}.critique.json`, then run
   `visual-asset-critic` on every other frame. The critic writes schema `1.1` with the frame,
   prompt, and brand-lock hashes. A moved `1.0` critique passes with a warning and ties to no
   bytes.

**Confirm.** Run the four validators against the moved tree:

```bash
python ~/.claude/shotkit-tools/validate_shots.py output/
python ~/.claude/shotkit-tools/validate_prompts.py output/
python ~/.claude/shotkit-tools/validate_critique.py output/
python ~/.claude/shotkit-tools/validate_provenance.py output/ --require-accept
```

The last one exits 0 only when every recorded hash matches the file on disk, every frame has a
critique for its round, and every shot's latest verdict is `ACCEPT`. Drop `--require-accept` to
check the chain without the verdict gate. A hash mismatch right after a migration means a file
changed after you hashed it. Recompute that hash.

### Added

- **`run.json`.** Records a `run_id`, a `created_at` instant, and a SHA-256 for `shots.json`,
  `text-overlays.json`, and `brand-lock.snapshot.md` as written, plus the generators targeted
  and a per-round record of prompt files with their hashes. Schema at
  `skills/storyboard-architect/templates/run.schema.json`. This is the file that turns a
  storyboard's name references into provable ones.
- **`tools/validate_provenance.py`.** Walks an output tree and recomputes every recorded hash.
  Catches a frame regenerated after its critique, a brand-lock edited mid-project, a frame with
  no critique for its round, two critiques for the same shot in the same round, skipped rounds,
  and a critique carrying another run's id. `--require-accept` makes it the pipeline stop
  condition; `--json` emits a machine-readable report. Its `--selftest` builds each of those
  failures from the bundled worked run.
- **`tools/validate_shots.py`.** Validates `shots.json` and `text-overlays.json` as instances:
  `end` after `start`, no duplicate ids, no gaps, no overlaps, span matching
  `project.duration_s`, overlay references resolving in both directions, every overlay
  reachable from some shot, overlay timing inside its shot window, and every overlay color
  present in the brand-lock palette.
- **Critique schema `1.1`.** Adds `run_id`, `round`, `created_at`, `image_sha256`,
  `prompt_ref`, `prompt_sha256`, `brand_lock_sha256`, `generator`, `model_version`, `seed`, and a
  `meta` passthrough. Every provenance field is required and nullable: `null` records that an
  input was unavailable, a missing key records nothing.
- **`tools/validate_prompts.py`.** Validates the prompt files the forge writes: header
  completeness, generator id, aspect agreement, the `max_prompt_words` ceiling, shot coverage,
  duplicate blocks, and the forge's two hard rules. Rule 1, no on-screen text copy inside a
  prompt. Rule 3, `environment` / `lighting` / `color_grade` appearing verbatim, with the
  character anchor as a warning since a shot with no person can omit it. Rule 3 is what keeps a
  series consistent, and it is the rule a fluent writer is most likely to paraphrase.
- **`tools/check.sh`.** One entry point for every check, called by CI, so a green local run
  means a green PR. It preflights `pyyaml` and `jsonschema` and prints one install command.
- **A `--selftest` on every validator.** Each builds failing fixtures and fails if the check
  does not catch them. `validate_critique.py` runs fourteen cases.
- **Worked run example** at `skills/visual-asset-critic/examples/worked-run/`: two shots through
  two rounds with real hashes, per-round prompts and frames, one critique per shot per round, and
  a rendered preview with verdict badges.
- **`run.json` for the bundled storyboard examples.**
- **Verdict badges in the HTML preview**, read from the critique tree.
- **`tools/_shotkit.py` and `tools/_template.py`**, shared internals for hashing, brand-lock
  parsing, output-tree conventions, and the template engine.

### Changed

- **The critique gate has a threshold.** Three or more `major` issues force `REJECT`, matching
  `critique-rubric.md`.
- **Revision mode stops on `REJECT`.** It lists the rejected shots and asks, since a REJECT
  means no fix path exists.
- **`post-level`-only shots are recorded on disk** in `run.json`'s `post_only_shots`, so the
  compositing work is written down.
- **`tools/shots-to-html.py` renders the skill's own template** through `_template.py`, so the
  CLI and the skill share one `preview.html.tpl`.
- **Every interpolated value in the preview is HTML-escaped**, so model-written prose cannot
  change the page structure.
- **The preview shows a run date and a render date, separately**, so re-rendering a page never
  restamps the run.
- **The preview reads `brand_lock_ref` from `shots.json`**, resolves frames from `shot.assets`
  before the path convention, and reads fonts from the brand-lock.
- **`shots.json` `on_screen_text` accepts an array** (schema `1.2`), so a shot can carry several
  overlays, as `text-overlays.json` always allowed.
- **`shot.assets.generated` entries carry `sha256`, `round`, `prompt_ref`, `prompt_sha256`, and
  `critique_ref`** (schema `1.2`). `accepted: true` requires a `critique_ref`.
- **`tools/validate_capabilities.py` compares the adapter prose to the matrix.** Word budgets
  sit inside `max_prompt_words`, and each adapter documents the `aspect_param` the matrix names.
- **`tools/validate_critique.py` accepts a directory** and enforces provenance coupling: a hash
  needs its path, `image_ref` cannot be null, and `HIGH` confidence needs an identified prompt.
- **`tools/validate_brand_lock.py` gained `--snapshot` and `--require-configured`.** The
  snapshot header is checked, and an unfilled template fails as a production brand-lock.
- **`tools/copy-prompt.py` reads revision files.** A block is found by its shot id, and comment
  lines inside a block are annotations, shown but never copied.
- **`install.sh` installs `tools/` and `brand-packs/`** to `~/.claude/shotkit-tools/` and
  `~/.claude/shotkit-brand-packs/`, so the paths the skills cite exist after an install.
  `--uninstall` removes all three. It skips `.DS_Store`, and `--help` prints plain usage.
- **CI calls `tools/check.sh`** and re-renders every bundled preview with a pinned timestamp,
  failing if a byte moves.
- **`critique-rubric.md` maps pass/soft/hard onto `minor`/`major`/`blocking`** and defers to the
  gate table.
- **`nano-banana` `aspect_param` is `aspectRatio`**, the name its API expects.
- **`midjourney` `max_prompt_words` is 100** and **`gpt-image` is 300**, matching their adapters.
  `max_prompt_words` is documented as a ceiling, with the adapter range as the target.
- **Font names in a brand-lock go in backticks** immediately after the label, in every pack,
  template and example.
- **Docs match the tree:** skill and adapter counts, what the schema and the validators each
  enforce, and `brand-lock-extractor` listed as shipped. A monthly price in
  `connecting-to-generators.md` now points at the live offer.

### Fixed

- Overlay reachability and palette membership in the bundled examples.
- The snapshot headers in the bundled examples carry a full UTC instant.
- A table row in `critique-rubric.md`.
- `SKILL.md` for the preview lists the previews where they live.
- `brand-packs/examples/saas-clean.md` typography parses.

### Not in this release

- **An approval log.** `run.json` records what was built and reviewed. Who approved it, and
  when, is not recorded.
- **Worked examples for Veo, Seedance, or Hailuo** in `one-shot-all-adapters/`. Each has a
  prompt example in its adapter file.
- **Deterministic application of `fix` strings.** The forge and critic apply English `fix`
  strings by judgement. The file formats are deterministic; the edit in between is a model
  reading a sentence.
- **A migration tool for v2.0.0 output trees.** The tools read the old layout; they do not
  move it.

## [2.0.0] - 2026-06-18

The QA loop closes: the critic now emits a machine-readable verdict, the prompt-forge can act on it, and the capability matrix is guarded so it can't silently rot.

### Added

- **`brand-lock-extractor` skill (fifth skill).** Point it at a website URL, brand book PDF, screenshots, or a written description and it produces a validate-ready `brand-lock.md` in the nine-section format, with a confidence and source flagged for every value. Kills the blank-template cold-start. Ships with an extraction rubric and a worked example (input assets plus the extracted brand-lock with audit trail).
- **Structured critique output.** `visual-asset-critic` now writes `output/critique.json` alongside the markdown critique, conforming to `skills/visual-asset-critic/templates/critique.schema.json`. A pipeline can gate on the verdict instead of parsing prose.
- **`tools/validate_critique.py`.** Validates a `critique.json` against the schema **and** enforces the gating invariant JSON Schema cannot express: any `blocking` issue forces `REJECT`, any `major` issue forbids `ACCEPT`. `--selftest` proves the gate fires (and runs in CI).
- **Generator capability matrix.** `skills/visual-prompt-forge/adapters/_capabilities.json` is the single source of truth for per-generator limits (`max_prompt_words`, `supports_text_render`, `supports_motion`, `aspect_param`, ...), with a companion `capabilities.schema.json`.
- **`tools/validate_capabilities.py`.** Schema-validates the matrix, enforces adapter-to-capability parity (every generator id has an adapter file and vice versa), and warns when an entry is past its freshness window.
- **Revision mode in `visual-prompt-forge`.** Consumes a `critique.json` and re-emits prompts for only the non-ACCEPT shots, branching on each issue's `fix_type` (prompt-level / re-roll / post-level). This is what closes the QA loop, and it stays file-native, no generator API calls.
- **Motion video lineup (fal.ai):** `kling` (default), `veo` (dialogue/lipsync + native audio), `seedance` (multi-shot sequences), `hailuo` (budget iteration) adapters, each with a capability entry.
- **Worked critique fixtures:** `skills/visual-asset-critic/examples/critique.accept.json` and `critique.revise.json`, exercised by CI.
- **shots schema v1.1:** optional `shot.assets` (source/generated frames) and a top-level `meta` passthrough. Backward compatible, every valid v1.0 file is a valid v1.1 file (verified against all bundled examples).
- **New doc** [`docs/the-qa-loop.md`](docs/the-qa-loop.md), the closed review loop end to end: critic verdict to revision to re-critique.

### Changed

- `shots.schema.json` bumped to v1.1 (additive, backward compatible).
- Adapter `.md` files now defer to `_capabilities.json` for numeric limits, the JSON owns the numbers, the prose owns the how-to-prompt guidance. Conflicts resolve to the JSON.
- `install.sh` hardened: array-based execution instead of `eval`, errors to stderr, added `--help`.
- CI runs the two new validators, including the critique-gate selftest.
- Regenerated `docs/images/social-preview.png` from a new versioned source file (it was a sourceless baked PNG). The card now reads v2.0.0 and reflects what shipped: `critique.json`, the revise loop (CRITIQUE to FORGE), and brand-lock-extractor feeding the brand-lock bar. The demo.gif and explainer videos are unchanged.

### Removed

- **`runway-sora` adapter and its capability entry.** Sora was discontinued; the motion lane moved to the fal.ai models the kit actually uses (Kling / Veo / Seedance / Hailuo). Swapping it was one capability-matrix edit and four adapter files, the model-agnostic design working as intended.

## [0.1.0], 2026-05-08

Initial public release.

### The four skills

- **`storyboard-architect`**. Brief into structured storyboard. Produces `storyboard.md`, `shots.json`, `text-overlays.json`, and `brand-lock.snapshot.md`. Validates against schemas. Per-shot rationale on every output.
- **`visual-prompt-forge`**. Shot data into model-specific prompts. Adapters for Midjourney v7, Flux 2 Pro, Ideogram v3, GPT Image 1.5/2, Nano Banana (Gemini 2.5 Flash Image), Seedream 4.5, and Runway/Sora.
- **`visual-asset-critic`**. Generated image plus intent into structured critique. ACCEPT, REVISE, or REJECT verdict with concrete prompt-level or post-level fixes.
- **`storyboard-html-preview`**. Storyboard files into a single self-contained HTML preview. No external dependencies. Brand-aware. Prints clean.

### Brand-pack pattern

- Brand-lock template (`brand-packs/_template.md`)
- WhyStrohm flagship example (`brand-packs/whystrohm.md`)
- Neutral B2B SaaS example (`brand-packs/examples/saas-clean.md`)

### Tooling

- One-line install for Claude Code (`install.sh`)
- Three validation scripts at the time (frontmatter, JSON schemas, brand-lock structure)
- Standalone HTML renderer (`tools/shots-to-html.py`)
- GitHub Actions workflow runs all validators on every PR

### Documentation

- `docs/why-this-exists.md`. The manifesto.
- `docs/the-five-layer-prompt.md`. The methodology.
- `docs/audit-trail-pattern.md`. Why brand-lock snapshots matter.
- `docs/connecting-to-video-pipelines.md`. How `shots.json` maps to a programmatic video framework.
- `docs/connecting-to-generators.md`. Where shotkit stops, where the pipeline starts.

### Worked examples

- 30-second pain-reframe-promise founder explainer (full output set)
- 60-second founder explainer (full output set)
- One shot rendered across all 7 generator adapters (`visual-prompt-forge/examples/`)

### Schemas

- `shots.schema.json` (v1.0)
- `text-overlays.schema.json` (v1.0)

### Compatibility

- Tested on Claude Opus 4.7 and Claude Sonnet 4.6
- Works in Claude.ai, Claude Code, Claude API
- Compatible with the SKILL.md open standard (Codex, Cursor, Gemini CLI, Antigravity, Windsurf, not officially tested)

## Release notes

The `v2.0.0` tag points at `39c2227`. The next commit, `673ee99`, added the full Apache-2.0
`LICENSE` text and refreshed `demo.gif`, so `LICENSE` at that tag is the short-form notice.
Fetch `main` for the complete licence. `v0.1.0` has no tag.

### Planned after 0.1.0

Recorded at the time. Of these, `brand-lock-extractor` shipped in 2.0.0. The other three are
still on the roadmap.

- `brand-lock-extractor` skill (PDF/image/URL into brand-lock.md)
- PDF and PPTX exporters
- User-supplied asset folder convention
- Duration-rescale workflow with beat-aware redistribution
