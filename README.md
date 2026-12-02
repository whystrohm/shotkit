<p align="center"><a href="https://whystrohm.com/shotkit"><picture><source media="(max-width: 700px)" srcset="docs/images/demo-phone.webp"><img src="docs/images/demo.webp" alt="Shotkit: plan the whole video before you generate a frame. One brand, 18 shots, one board, with clips from that run playing behind the Canvas board." width="100%"></picture></a></p>

<h3 align="center">Ship on-brand video at scale.</h3>

<p align="center">Plan every shot on a board, check every frame, render every size.<br>
Bring your own footage or use AI where it helps. Every price waits for your yes.<br>
It runs on your Mac, with Claude Code or Codex, and your own keys.</p>

<p align="center"><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a></p>

<p align="center">
  <a href="https://github.com/whystrohm/shotkit/actions/workflows/validate-skills.yml"><img alt="Checks" src="https://github.com/whystrohm/shotkit/actions/workflows/validate-skills.yml/badge.svg"></a>
  <a href="https://github.com/whystrohm/shotkit/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/whystrohm/shotkit?include_prereleases&label=release&color=E4552A"></a>
  <a href="LICENSE"><img alt="Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-informational"></a>
  <a href="https://github.com/whystrohm/shotkit"><img alt="Stars" src="https://img.shields.io/github/stars/whystrohm/shotkit?style=flat&color=informational"></a>
</p>

<p align="center">
  <a href="https://whystrohm.com/shotkit"><strong>Full tour</strong></a> ·
  <a href="#try-canvas">Try Canvas</a> ·
  <a href="https://whystrohm.com/blog/shotkit-canvas-one-real-run">Watch a real run</a> ·
  <a href="https://whystrohm.com/shotkit/examples/whystrohm-how-we-work/board.html">Open its board</a> ·
  <a href="#install">Claude Code</a> ·
  <a href="#use-canvas-from-codex">Codex</a>
</p>

<p align="center"><strong>New in 3.9:</strong> plan a trailer, a film or a scene. Scenes, camera coverage, and a lock<br>
for every person, place and prop that comes back. Free and open source. <a href="https://github.com/whystrohm/shotkit/releases">Get it</a> · <a href="docs/long-form.md">How long form works</a></p>

## What it does

Making one clip is easy now. Shipping fifty that look like one brand is not. Shotkit gives
that work a board: plan it, leave notes, break it, make it better, and render the version you
approve. It still takes your taste.

- **Remakes only the misses.** Generate the frames, let the critic find the ones that miss,
  and remake just those. A frame that passed is never made again, so a miss costs you one
  frame, not the run, and the plan and the cut stay where they were.
- **Keeps it on brand.** Paste your website. Shotkit saves your colours, type, voice and
  never-rules, and plans and checks every shot against them.
- **Remembers what you like.** Like or dislike a clip, caption or render and say why. Canvas
  keeps it as a preference for that brand that you can read and edit, and its chat follows
  it next time. Nothing is trained on your files.
- **Starts from your own footage.** Point it at a folder of photos and clips, or a long
  recording with its transcript. Shotkit picks a file for each shot and says why, flags the
  weak ones and names what is missing.
- **Uses AI for concepts and gaps.** Generate frames and clips to test an idea or fill a
  shot you cannot film. Not every generation is good, so a critic checks each one, only the
  misses are redone, and nothing runs until you approve the price.
- **Plans long pieces, sketch first.** A trailer, a film or a scene with dialogue is
  planned in scenes, and every shot is sketched in pencil before any frame is made. Every
  person, place and prop that comes back gets a lock, and the same faces hold from panel to
  panel. [What is built and what is not](docs/long-form.md).
- **Lets you see and cut.** Every clip plays on the board. Move shots, trim clips, change
  the lines and render the cut in 16:9, 9:16, 4:5 and 1:1 with Remotion.
- **Sets your type.** Six designed looks with motion, in your colours and fonts, or match the
  type from a post you already ran. Add your track and the reel edit cuts on the beat.
- **Shows the storyboard right away.** Every shot is sketched from its plan on the first run:
  the shot size, the angle, the camera move and your line, in your colours. Your photo or a
  generated frame replaces the sketch when it arrives.
- **Shares the plan.** A storyboard page, a client page you can print to PDF, stills, and a
  deck you can work from in PowerPoint, Keynote or Google Slides.
- **Hands off to your editor.** Export the cut as an edit decision list (CMX 3600) for
  Premiere or Resolve, the on-screen lines as timed captions, and a shot list for the crew.
  See [Export](docs/export.md).
- **Built for agents.** Claude Code plans the shots and a separate critic checks each frame.
  Codex can read the Canvas board and make edits you can undo. Every spend waits for your yes.

## Long form: sketch the whole film first

<p align="center"><a href="https://whystrohm.com/shotkit#long-form"><img src="docs/images/sketch-first.webp" alt="One Shotkit run of The Orchard, an invented short film: one line in Claude Code, the questions, the story, the count, the lock pictures, then every shot sketched in pencil on the board, five sketches sent back, only those remade, and each frame made from its sketch." width="100%"></a></p>

1. **One line.** A brief or a script, in Claude Code.
2. **Questions.** Only what the line leaves open: length, where the pictures come from,
   speech, the look.
3. **The story.** One sentence, then half a page. You say yes.
4. **The count.** Scenes and shots, which to film and which to generate. You say yes.
5. **Locks.** One approved picture for each person, place and prop.
6. **Sketches.** Every shot in pencil, drawn from the lock pictures:
   `sk generate output/ --model flux-3-edit --prompts flux --sketches`.
7. **The check.** Each sketch is held to its shot. Only the misses are made again.
8. **Frames.** Each frame is made from its approved sketch, on the same lines.

The film is one run of the Orchard, an invented short film: 14 shots in three scenes. Five
of the fourteen sketches came back, and only those five were made again.
[How long form works](docs/long-form.md).

**Made with it: The Tools Change.** A one-minute WhyStrohm film, from the first hand on a cave
wall to now. 25 shots planned and 22 sketched first in one Shotkit run; the check sent back a
boy in a T-shirt in the cave, painted hands where there should be stencils and motor cars in an
1851 print, and only those were made again. NASA, U.S. Army, Prelinger and Lumière archive was
scanned and placed as the run's own media. Cut and sound by WhyStrohm.

<p align="center"><a href="https://whystrohm.com/films/the-tools-change"><img src="docs/images/the-tools-change.jpg" alt="The Tools Change: hand stencils on a cave wall, in copper, with the title" width="100%"></a></p>

<p align="center"><a href="https://whystrohm.com/films/the-tools-change#made"><img src="docs/images/the-tools-change-run.webp" alt="The real Shotkit run behind The Tools Change: the Drawings switch turns every shot on the board into its pencil sketch, then a sketch beside the frame made from it." width="100%"></a></p>

[Watch the film](https://whystrohm.com/films/the-tools-change) (contains flashing images) ·
[Watch the run in Shotkit, 38 seconds](https://whystrohm.com/films/the-tools-change#made) ·
[How it was made](https://whystrohm.com/films/the-tools-change#made) ·
[The full breakdown, step by step](https://whystrohm.com/blog/how-to-make-a-company-overview-video)

## Two ways to use it

| | **Plugin** · in Claude Code | **Canvas** · for Mac |
|---|---|---|
| **Best for** | Turning a brief and your photos into a clear plan to share | Planning, checking and cutting the video in one place |
| **You get** | A storyboard page, a client page you print to PDF, a PowerPoint deck, stills and a rough cut | The plugin's plan plus chat, prices you approve, clips on a live board, and cuts in every size |
| **Start** | `/plugin install shotkit --marketplace whystrohm/shotkit` · [steps](#install) | Download from [Releases](https://github.com/whystrohm/shotkit/releases), run `./start.sh --open` · [steps](#try-canvas) |

## How it works

![1. Add your brand from your website. 2. Plan the board: say what you want or bring footage. 3. Approve the price: nothing runs until you say yes. 4. Check every frame: a critic sends the misses back. 5. Cut every size: trim, move and render 16:9, 9:16, 4:5 and 1:1.](docs/images/how-it-works.png)

Our run for WhyStrohm: five shots, three sent back and remade, four sizes, about ten minutes
from brief to clips and $2.34 of generation at fal's quoted prices.

## See it in Canvas

Recorded in the app, start to finish: open it, add your brand, ask for a video, approve the
price, let the critic check the frames, move shots and pin notes, then cut every size.
[Watch the 55-second film](https://whystrohm.com/blog/shotkit-canvas-one-real-run) ·
[The eight steps as a loop](docs/images/canvas-tour.webp)

## Try Canvas

Canvas runs on macOS. It needs Python 3.10 or later.

1. From [Releases](https://github.com/whystrohm/shotkit/releases), download
   `shotkit-canvas-*.zip` and the matching `.zip.sha256` into their own folder.
2. Verify, extract and open it:

   ```sh
   shasum -a 256 -c shotkit-canvas-*.zip.sha256 &&
   unzip shotkit-canvas-*.zip &&
   cd shotkit-canvas &&
   ./start.sh --isolated --open --port 0
   ```

3. Open the bundled example **WhyStrohm · How it works** and play it.

To preview and render cuts, install Node.js and run `npm ci` and `npm run build` once in the
Canvas folder. Cuts render with [Remotion](https://www.remotion.dev); if you render for a
company, check [Remotion's license](https://www.remotion.dev/license).

### Connect Claude in Canvas

Run `./start.sh --open`, then paste a key from
[Claude Console](https://platform.claude.com/settings/keys) in **Settings and keys → Claude**.
Now you can add brands, plan videos and chat. The key stays in the macOS Keychain.

### Make frames and clips from Canvas

Generation also needs Claude Code signed in, a clone of this repo and a
[fal.ai](https://fal.ai) key saved in **Settings and keys**. Start Canvas this way and plan
the video in this mode:

```sh
SHOTKIT_HOME=/path/to/shotkit SHOTKIT_CANVAS_DATA="$HOME/.shotkit/canvas" python3 serve.py --open
```

Claude Code writes the prompts, runs the critic and writes revisions. Shotkit's tools price
and make the frames and clips. Every quote waits for your approval.

### Use Canvas from Codex

Start Canvas on port **4711**, sign in with `codex login` and add the Canvas MCP server:

```sh
codex mcp add shotkit-canvas -- python3 "/path/to/shotkit-canvas/mcp.py"
```

Codex can then list boards, read shots and notes, and make edits you can undo. For another
port, pass `--env SHOTKIT_CANVAS_URL=http://127.0.0.1:PORT` before the `--`.

### Long recordings

Start a storyboard from a timecoded transcript (an SRT file) and add the MP4 recording.
Canvas splits it into chapters and shots at the timecodes, plays each piece, and cuts any
chapter straight from the recording. You can also start from a script, one shot per line.

### Install

In Claude Code:

```
/plugin install shotkit --marketplace whystrohm/shotkit
/shotkit:shotkit 30-second launch video for https://example.com, 9:16
```

Then ask for the next step in plain words: "check the frames", "export the stills".

<details>
<summary>More setup</summary>

**Older Claude Code** (before 2.1.275): `/plugin marketplace add whystrohm/shotkit`, then
`/plugin install shotkit@shotkit`. **Without plugins:** clone this repo and run
`./install.sh`; the command is then `/shotkit`.

**Open a run in Canvas.** `sk` is in the plugin's `tools/` folder, at
`~/.claude/shotkit-tools/sk` after `./install.sh`, and at `tools/sk` in a clone.

```bash
sk workspace "/path/to/project" --runtime "/path/to/shotkit-canvas" --open
```

`sk doctor` checks the setup. `--rules-only` reviews without AI, `--port 0` picks a free port.

**Your brand by hand.** Start from `brand-packs/_template.md`. See
[`brand-packs/README.md`](brand-packs/README.md) and
[a worked example](skills/brand-lock-extractor/examples/brand-lock.md) based on whystrohm.com.

**Codex tools.** `board_state` lists runs, `storyboard_state` reads one board with its
revision, and `run_commands` edits it when you pass that revision as `expected_board_revision`.

</details>

## What you get

| | |
|---|---|
| **The board** | Every shot, prompt, frame, verdict and clip on one page. It opens offline. |
| **Your files, organized** | Frames and clips filed by round and shot. Round 2 never overwrites round 1. |
| **Cuts** | Editable cuts in every size, with your lines in your type. |
| **Exports** | Carousel stills, a PowerPoint deck, a rough-cut MP4, a shot list, subtitles and an edit list. |
| **A client page** | The plan as a clean page you can send or print before anything is made. |
| **A record** | Every input pinned by hash. Approvals and fal request IDs saved with the run. |

Everything stays in a folder on your computer. What goes out: the pages Add a brand reads,
your requests to Claude, price checks and the jobs you approve on fal, Google Fonts when a
board is online, and anything you choose to send to GoHighLevel. [Security and data](SECURITY.md)

## Examples

**The Tools Change: a one-minute film, planned, sketched and checked in Shotkit.** The plan, the 22 sketches, the check that sent three shots back, the archive placed, and the cut. [Watch it](https://whystrohm.com/films/the-tools-change) (contains flashing images) · [How it was made, step by step](https://whystrohm.com/blog/how-to-make-a-company-overview-video)

**WhyStrohm: one real run, as a film.** The brief, the plan, the approved price, the check that sent three shots back, the remake and the cut. Made with Shotkit, plus WhyStrohm post work. [Watch it with sound in every size](https://whystrohm.com/films) (contains flashing images) · [Open its board](https://whystrohm.com/shotkit/examples/whystrohm-how-we-work/board.html)

[![A ball rolls through one real Shotkit run in 3D: brief, plan, approve, check, remake, cut.](docs/images/example-run-roll.jpg)](https://whystrohm.com/films)

Two real WhyStrohm runs. Each picture opens the live board.

| How we work · made in Canvas · 16:9 | Media Tsunami · 16:9 |
|---|---|
| [![The How we work board](docs/images/example-whystrohm-how-we-work.jpg)](https://whystrohm.com/shotkit/examples/whystrohm-how-we-work/board.html) | [![The Media Tsunami board](docs/images/example-whystrohm-media-tsunami.jpg)](https://whystrohm.com/shotkit/examples/whystrohm-media-tsunami/board.html) |

**The Orchard: a long piece, planned and checked.** An invented scene in three parts: 14 shots,
6 locks, two rounds of pictures and a review of every frame, with the lock pictures each one
was held against. The pictures were made by an outside image model. Shotkit planned, drew,
tracked and checked them. It ships in the repo:
`tools/sk board skills/long-form-architect/examples/the-orchard-three-scenes --serve --open`

![The Orchard board, scene 2: the scene's hour, light and people, then three shots with their verdicts, camera positions and spoken lines.](docs/images/example-the-orchard.jpg)

<details>
<summary>Under the hood</summary>

**The skills**

| Skill | What it does |
|---|---|
| `shotkit` | Runs the others in order and opens the board |
| `brand-lock-extractor` | Website, PDF or screenshots → `brand-lock.md` |
| `storyboard-architect` | Brief → `storyboard.md` and `shots.json` |
| `long-form-architect` | Idea or script → a trailer, film or scene planned in scenes, with locks for people and places |
| `visual-prompt-forge` | Shots → prompts for 10 generators |
| `visual-asset-critic` | Frame and intent → a verdict and `critique.json` |
| `storyboard-html-preview` | Storyboard → one shareable page |

**The run folder**

```
output/
├── run.json             # every input pinned by hash
├── storyboard.md        # shot by shot, for people
├── shots.json           # the same, for tools
├── brand-lock.snapshot.md
├── prompts/round-1/     # one file per generator
├── frames/round-1/      # yours or generated
├── clips/round-1/
├── critiques/round-1/   # one verdict per shot
├── approvals/           # a person's yes, from `sk approve`
├── export/              # stills, deck, rough cut
├── board.html
└── preview.html         # the client page
```

**A person's approval.** `sk approve output/ --by "Your Name" --what frames` records who
approved what, by hash. The board says when an approval no longer holds.

**Offline example.** From a clone, `tools/sk board --example` builds the bundled Brightdock
board, a fictional software launch.

</details>

## Docs

[Quickstart](https://whystrohm.com/shotkit/docs/quickstart) ·
[Your own photos and clips](docs/own-media.md) ·
[Trailers, films and scenes](docs/long-form.md) ·
[Frames and clips with fal.ai](docs/generate-with-fal.md) ·
[Designed frames](docs/designed-frames.md) ·
[Export](docs/export.md) ·
[The check and revise loop](docs/the-qa-loop.md) ·
[Brand locks](docs/brand-lock-anatomy.md) ·
[The audit trail](docs/audit-trail-pattern.md) ·
[Connecting generators](docs/connecting-to-generators.md) ·
[Changelog](CHANGELOG.md)

## Done for you

Shotkit is free, and it is the base of how WhyStrohm makes video. Our own setup runs more on
top of it: more plugins, effects, sound and voice models. If you want that built for your
brand, we set it up and run it: your brand, footage library and templates, finished videos in
every size, and posting every month. [Talk to us](https://whystrohm.com/apply).

## Feedback

Show us what you make, tell us what broke or what you want next.
[Start a discussion](https://github.com/whystrohm/shotkit/discussions),
[open an issue](https://github.com/whystrohm/shotkit/issues), or write to
[hello@whystrohm.com](mailto:hello@whystrohm.com). Your comments decide what comes next.

## Contributing, license and who built this

Pull requests are welcome: run `tools/sk check` first. See [CONTRIBUTING.md](CONTRIBUTING.md)
and [SECURITY.md](SECURITY.md). Apache 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE); the
license does not grant rights to the Shotkit or WhyStrohm names.

Yuri Strohm made Shotkit at [WhyStrohm](https://whystrohm.com). OpenAI Codex and Anthropic
Claude helped with the code and review.
