# Tools

Python helpers that keep the repo honest, gate a real project's output, and render previews
without invoking Claude.

## Requirements

Python 3. Run the tools through `sk` and there is nothing to install:

```bash
tools/sk board output/ --open     # the board
tools/sk workspace output/ --open # Canvas, with a local runtime configured
tools/sk validate output/         # every check a storyboard has to pass
tools/sk check                    # every check in this repo
tools/sk doctor                   # what is installed
```

`board.py`, `shots-to-html.py` and `copy-prompt.py` use the standard library only. The
validators also need `pyyaml` and `jsonschema`. `sk` puts those in a private environment
at `tools/.venv` the first time a validator runs. To run a validator directly instead,
use any Python that has the two packages.

## Where the tools are

In a repo clone they are in `tools/`. `./install.sh` copies them to
`~/.claude/shotkit-tools/` (or `./.claude/shotkit-tools/` with `--project`), and the
brand packs to `~/.claude/shotkit-brand-packs/`. Every command below works from either
place. The examples use the repo path; after an install, swap `tools/` for
`~/.claude/shotkit-tools/`.

The installed tools find the skills in `~/.claude/skills/`, but they only look at the
seven shotkit skills. Other skills in that folder are never checked.

`install.sh` also writes `~/.claude/shotkit-tools/VERSION`. Line 1 is the shotkit
version from the repo's `VERSION` file. Line 2, when the install came from a git clone,
names the exact checkout.

## Canvas workspace

`sk workspace RUN_OR_OUTPUT_DIR` starts a local Canvas installation with the
selected run. Use a Canvas installation with workspace API 1. Set
`SHOTKIT_CANVAS_HOME` to the Canvas folder or pass
`--runtime /path/to/shotkit-canvas`. A project folder, its `output/` folder, or
a standalone run folder can be used. The CLI passes the absolute path and
keeps the run files in place.

Use `--open` to open the selected review page, `--rules-only` to skip the AI
connection, or `--port 0` to pick an available localhost port. Use
`--isolated` to skip discovery of other projects and saved keys. This command
uses the local Python runtime and needs no validator dependencies. If Canvas
is unavailable, the standalone board remains available with
`sk board RUN_OR_OUTPUT_DIR --open` using the directory that contains `shots.json`.

## Run everything

```bash
./tools/check.sh                          # every check, with output
./tools/check.sh --quiet                  # pass/fail lines only
~/.claude/shotkit-tools/check.sh --quiet  # the same checks, run against an install
PYTHON=python3.12 ./tools/check.sh
```

This is exactly what CI runs, so a green local run means a green PR. `check.sh` finds
its own folder, so it runs from a clone or from an install, from any working directory.

Every validator below also ships a `--selftest` that constructs failing fixtures and fails if
the check does not catch them. A validator that silently stops catching things is worse than
no validator, and the selftests are how that gets noticed.

## Repo checks

### `validate_skills.py`

Checks each of the seven shotkit `SKILL.md` files has the required YAML frontmatter, a
`name` that matches its directory and a substantive `description`. Other skills in the
same folder are not checked. In a repo clone, a directory under `skills/` that is not one
of the seven is an error, because `install.sh` would skip it.

```bash
tools/sk validate_skills.py
tools/sk validate_skills.py --selftest
```

### `validate_contracts.py`

Checks the shared schemas in `contracts/`: each is valid JSON Schema with `$id`, `title` and
`description`, its `$id` ends with its own filename, and every example in `contracts/examples/`
passes it. `--against <repo>` checks that repo's `contracts/` copies are byte-identical. After an
install there is no `contracts/` folder, so it reports a skip.

```bash
tools/sk validate_contracts.py
tools/sk validate_contracts.py --against ../whystrohm-voice-extract
tools/sk validate_contracts.py --selftest
```

### `validate_schemas.py`

Checks every `*.schema.json` file in the seven shotkit skills is itself valid JSON Schema
(Draft 2020-12) and carries `$id`, `title`, and `description`.

```bash
tools/sk validate_schemas.py
tools/sk validate_schemas.py --selftest
```

It validates schemas, not instances. For instances, see `validate_shots.py`.

### `validate_capabilities.py`

Checks the generator capability matrix
(`skills/visual-prompt-forge/adapters/_capabilities.json`) against
`capabilities.schema.json`, then checks it against the adapter prose that defers to it:

- every generator id has an adapter `.md` and every adapter `.md` has an entry
- no adapter advertises more words than its own `max_prompt_words` ceiling
- every adapter documents the `aspect_param` the matrix says to send
- no `notes` field cites a word count above its own ceiling
- warns when the matrix or an entry is past its 120-day freshness window

```bash
tools/sk validate_capabilities.py
tools/sk validate_capabilities.py --selftest
```

The prose checks keep the matrix and the adapter files in step, so the rule that the JSON
wins is checked rather than trusted.

### `validate_brand_lock.py`

Checks a brand-lock has all required sections and Identity fields, that its palette declares
the five roles the HTML preview maps onto CSS variables, and that its fonts are in the
backticked form the tools read.

```bash
tools/sk validate_brand_lock.py brand-packs/whystrohm.md
tools/sk validate_brand_lock.py --require-configured brand-packs/whystrohm.md
tools/sk validate_brand_lock.py --snapshot output/brand-lock.snapshot.md
tools/sk validate_brand_lock.py --snapshots     # every snapshot in the seven skills
tools/sk validate_brand_lock.py --selftest
```

A brand-pack may be an unfilled template; that is what a template is. A snapshot may not, and
`--snapshot` additionally requires the `<!-- snapshot taken: ... -->` and
`<!-- source: ... -->` header, with a full UTC instant preferred over a bare date.

## Project checks

These run against a project's output directory, not the repo.

### `validate_shots.py`

Validates `shots.json` and `text-overlays.json` as instances, plus every cross-field and
cross-file rule JSON Schema cannot express: `end` after `start`, no gaps or overlaps, span
matching `project.duration_s`, overlay references resolving in both directions, every overlay
reachable from some shot, overlay timing inside its shot window, and every overlay color
present in the brand-lock palette.

```bash
tools/sk validate_shots.py output/
tools/sk validate_shots.py path/to/shots.json
tools/sk validate_shots.py --examples     # every bundled example
tools/sk validate_shots.py --selftest
```

Warnings cover the judgement calls: overlay copy repeated in a shot subject, a raw hex in a
subject, shot ids out of chronological order, a font the brand-lock does not declare.

### `validate_prompts.py`

Validates the prompt files `visual-prompt-forge` writes, against `shots.json` and the
capability matrix. Header completeness, generator id, aspect agreement, the
`max_prompt_words` ceiling, shot coverage, duplicate blocks, and the forge's two hard
rules: no on-screen text copy inside a prompt, and `environment` / `lighting` /
`color_grade` appearing verbatim.

```bash
tools/sk validate_prompts.py output/
tools/sk validate_prompts.py output/prompts/round-1/flux.txt
tools/sk validate_prompts.py --examples
tools/sk validate_prompts.py --selftest
```

The verbatim check is the reason this file exists. Series consistency depends on the
series_lock anchors landing unedited in every prompt, and that is the easiest rule in the
kit to break, because paraphrasing an anchor is what writing good prose feels like.

The character anchor is a warning rather than an error: a shot with no person in it can
legitimately omit it, and the message says so, so you can confirm rather than guess.

A shot that overrides `environment_ref` or `lighting_ref` is checked for its override text
instead of the series anchor. Comment lines inside a block are never prompt text:
`# params:`, `# fix`, `# variant:`, and `# covers:`, which names the other shots a
multi-shot sequence renders. A parameters line written as a second `# shot_NN, ...` header
fails as a duplicate block, and the error names the `# params:` form.

### `validate_critique.py`

Validates a critique against `critique.schema.json` **and** the two invariants the schema
cannot hold.

The gate: any `blocking` issue forces `REJECT`, three or more `major` issues force `REJECT`,
one or two `major` forbid `ACCEPT`.

The provenance rules, from schema version `1.1`: a hash without its path is not a reference,
`image_ref` may not be null, `HIGH` confidence requires the shot, brand-lock, and prompt all
to be identified, and a named generator has to exist in the capability matrix.

```bash
tools/sk validate_critique.py output/critiques/round-1/shot_03.critique.json
tools/sk validate_critique.py output/          # every critique in the tree
tools/sk validate_critique.py --examples
tools/sk validate_critique.py --selftest
```

Version `1.0` critiques still pass, with a warning: they carry a verdict and no way to tie it
to the bytes it reviewed.

### `validate_provenance.py`

Walks an output tree and recomputes every recorded hash. This is the tool that answers "does
this verdict still describe the file it reviewed."

```bash
tools/sk validate_provenance.py output/
tools/sk validate_provenance.py output/ --require-accept
tools/sk validate_provenance.py output/ --json
tools/sk validate_provenance.py --selftest
```

It catches, with a selftest for each:

- a frame regenerated after its critique (`image_sha256` no longer matches)
- a brand-lock edited mid-project (`brand_lock_sha256` no longer matches `run.json`)
- a frame on disk with no critique for its round, never reviewed at all
- two critiques for the same shot in the same round, two operators colliding
- rounds that skip a number, or a critique whose `run_id` belongs to another run

`--require-accept` makes it the pipeline stop condition: exit 0 only when the chain is intact,
every shot in `shots.json` has at least one critique, *and* every shot's latest verdict is
ACCEPT. A shot with no critique is reported as "no critique" and keeps the gate shut, with a
selftest for an unreviewed tree, a partly reviewed tree, and an all-ACCEPT tree.

## Rendering

### `media.py`

Starts a storyboard from photos and clips the user already has. Standard library only;
`ffmpeg` and `ffprobe` are used when installed, and are what reads a clip.

```bash
tools/sk media scan ~/Desktop/shoot --out output/   # list every file, make thumbnails
tools/sk media list output/                         # what was found, what Claude saw, where it went
tools/sk media place output/                        # copy each file to the shot the plan gave it
tools/sk media --selftest
```

`scan` never moves or changes a file. Scanning again adds only new files and keeps ids
and notes. `place` reads each shot's `source` in `shots.json`, copies a photo to
`frames/round-1/` and a clip to `clips/round-1/` with its first frame beside it, and
never replaces a frame the critic has reviewed. See
[Start from your own photos and clips](../docs/own-media.md).

### `shots-to-html.py`

Renders an output folder into a single `preview.html`.

```bash
tools/sk shots-to-html.py output/
tools/sk shots-to-html.py output/ --inline-images
tools/sk shots-to-html.py output/ --out review.html
tools/sk shots-to-html.py output/ --rendered-at 2026-07-30T00:00:00Z
tools/sk shots-to-html.py output/ --no-web-fonts
tools/sk shots-to-html.py --selftest
```

Fonts come from the brand-lock. A value such as `Archivo Bold 700 wdth 80` is split into a
quoted family, a weight and a width, and each is set as its own CSS property. The mono font
comes from the brand-lock's Mono line, with the system mono stack when there is none. The
page links each brand font from Google Fonts, one stylesheet per family, and falls back to
the system stack offline. `--no-web-fonts` leaves the links out.

It renders `skills/storyboard-html-preview/templates/preview.html.tpl`, the same structural
template the skill uses, through the small engine in `_template.py`, so the CLI and the skill
cannot drift apart.

Everything interpolated is HTML-escaped. Shot subjects and rationales are model-generated
prose, and an unescaped angle bracket would change the page structure.

`--rendered-at` pins the render timestamp, which makes output reproducible. CI re-renders
every bundled preview with a pinned value and fails if a byte moves.

The page shows two dates, deliberately: the **run** date from `run.json`, and the **render**
date. A single "Generated" date meant re-rendering a preview restamped the run as today.

### `copy-prompt.py`

Pipes one shot's prompt to the clipboard so you can paste into a generator UI without hunting
through the file.

```bash
tools/sk copy-prompt.py output/prompts/round-1/flux.txt
tools/sk copy-prompt.py output/prompts/round-2/revised-flux.txt --shot shot_02
tools/sk copy-prompt.py output/prompts/round-1/flux.txt --list
tools/sk copy-prompt.py --selftest
```

Reads both file shapes the forge writes. Comment lines inside a shot block are annotations and
never land in the clipboard, so a revision file's `# fix [...]` notes and every `# params:`
line are shown but not copied. `--list` counts each kind by name: params lines, fix notes,
variant lines, covers lines, and other notes.

Pure standard library. `pbcopy` on macOS, `xclip` or `xsel` on Linux, `clip` on Windows.

### `approve.py`

Records that a person approved the plan or the accepted frames. A critique is a model's
review, and this is the other half.

```bash
tools/sk approve output/ --by "Dana Reyes"
tools/sk approve output/ --by "Dana Reyes" --what frames --note "ok to shoot"
tools/sk approve output/ --by "Dana Reyes" --what delivery
tools/sk approve output/ --list
tools/sk approve.py --selftest
```

Each approval is a new file in `output/approvals/` with the hash of `shots.json`, and for
frames the hash of each shot's latest critique. Nothing else is edited. Frames can be
approved only when every shot's latest critique is ACCEPT. `validate_provenance.py` and
the board report an approval that no longer holds. The name is whatever was typed: a
record, not a signature.

### `deliver.py`

Makes the files to send, from exactly the pictures and clips named in a delivery approval.

```bash
tools/sk deliver output/                    # the deck and the editor's files
tools/sk deliver output/ deck edit cut stills
tools/sk deliver output/ --check            # is it ready? writes nothing
tools/sk deliver --verify <delivery folder> # needs only the folder
tools/sk deliver.py --selftest
```

It copies the approved files to an empty folder and runs `export.py` there, checks the
result and the run again, then puts the folder in `output/export/deliveries/`. Exit codes:
0 done, 2 asked wrongly, 3 not approved or no longer approved, 5 a file could not be made,
written or verified, 6 the run changed meanwhile. Guide:
[`docs/export.md`](../docs/export.md#send-only-what-was-approved).

### `design.py`

Draws frames in code from the brand lock, for shots that show interface, data or words.
No model is involved, and the same card draws the same picture.

```bash
tools/sk design output/            # draw every card in output/design/cards.json
tools/sk design output/ --check    # draw again and compare with design/receipt.json
tools/sk design --kinds            # the kinds of card and what each takes
tools/sk design.py --selftest
```

Guide: [`docs/designed-frames.md`](../docs/designed-frames.md).

### `export.py`

Turns a run into files to post, present and play. Everything goes to `output/export/`.

```bash
tools/sk export output/                    # everything this computer can make
tools/sk export output/ stills --size 4x5  # one image per shot with its text on it
tools/sk export output/ deck               # storyboard.pptx, one slide per shot
tools/sk export output/ cut --music a.wav  # rough-cut.mp4
tools/sk export.py --selftest
```

The board draws one shot alone at `board.html?still=shot_01`, and the tool photographs
that page with a browser that has no window, so a still carries the board's own type.
The deck is written with the standard library and needs nothing. Stills need Chrome,
Edge, Brave or Chromium (`SHOTKIT_BROWSER` names one somewhere unusual). The cut needs
`ffmpeg`. Guide: [`docs/export.md`](../docs/export.md).

## Internal modules

Not entry points. Imported by the tools above.

- `_shotkit.py`, hashing, run ids, brand-lock parsing, and the output-tree path conventions.
  One copy, so no two tools can disagree about what a palette or a frame path is.
- `_template.py`, the template engine: `{{var}}`, `{{{raw}}}`, `{{#each}}`, `{{#if}}`. Only
  the subset `preview.html.tpl` uses, deliberately.

## Adding new tools

- Make it executable (`chmod +x`)
- Add a usage docstring at the top of the file
- Give it a `--selftest` that proves the check fires
- Document it in this README
- Wire it into `tools/check.sh`, which is what CI calls

Keep tools dependency-light. PyYAML, jsonschema, and the standard library are the baseline.
