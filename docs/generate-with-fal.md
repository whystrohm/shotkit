# Make the frames and clips with fal.ai

Shotkit writes the prompts. From 3.3.0 it can also send them: stills and video clips,
made on [fal.ai](https://fal.ai) with your own key and saved where the board and the
critic look. This is optional. Every prompt still works pasted into a generator by hand.

fal is a separate company. Shotkit has no partnership with it and takes no share of what
you spend there. fal bills your account for each generation, at the price shown on that
model's page.

## 1. Connect your key

1. Make an account at [fal.ai](https://fal.ai) and add credit.
2. Create a key at [fal.ai/dashboard/keys](https://fal.ai/dashboard/keys).
3. Give it to Shotkit in one of two ways.

In the shell, for this session:

```bash
export FAL_KEY="your-key"
```

Or in a file named `.env` in your project folder, so it is there every time:

```
FAL_KEY=your-key
```

Add `.env` to your `.gitignore`. Shotkit reads the key, sends it to fal and nowhere
else, and never prints it or writes it to a file.

## 2. See the plan first

Nothing is spent until you add `--yes`. Without it you get the plan:

```bash
~/.claude/shotkit-tools/sk generate output/ --model flux
```

```
  model    fal-ai/flux-2-pro
  prompts  flux
  make     shot_01  round 1  image_size=portrait_16_9, output_format=png, seed=41207
  make     shot_02  round 1  image_size=portrait_16_9, output_format=png, seed=41207
  ...

  This would send 5 requests to fal, one frame each.
  fal bills your account. The price is on https://fal.ai/models/fal-ai/flux-2-pro
  Nothing was sent. Add --yes to run it.
```

It lists each request and anything it will skip, with the reason.

## 3. Make the frames

```bash
~/.claude/shotkit-tools/sk generate output/ --model flux --yes
```

Each still is saved as `output/frames/round-N/shot_NN`, with the suffix of the format fal returned, usually `.png`. A live board picks them up
as they land. Then ask Claude to check the new frames.

In Claude Code you can just ask: "Make the frames with Flux on fal." Claude shows you
the plan and the number of requests, and runs it when you say yes.

### With reference pictures

A prompt that lists pictures on a `# refs:` line is sent with those pictures, in that
order, to a model that takes reference pictures, such as `flux-3-edit`:

```
# shot_004
# refs: sketches/round-1/shot_004.jpg, locks/lock_tomas.png, locks/lock_kitchen.png
# params: resolution=2k
Image 1 is a pencil storyboard sketch. Turn it into a photograph...
```

Each picture must be a file in the run folder. A shot whose pictures cannot all be
sent is not sent at all. Besides the seed and the negative prompt, `# params:` can set
`resolution`, when the model lists that value. A higher resolution can cost more, and the
plan shows it before anything is sent. Nothing else on that line is sent: a prompt file can
come from someone else's run, so it cannot turn a safety setting down.

### Sketches

`--sketches` sends the prompts in `prompts/sketches/round-N/` and saves each result to
`sketches/round-N/`. Their checks go in `critiques/sketches/round-N/`. See
[Sketch first](long-form.md#sketch-first).

## 4. Make the clips

A video model starts from a shot's frame, so make and check the stills first.

```bash
~/.claude/shotkit-tools/sk generate output/ --model kling --yes
```

A clip prompt may name the frame it starts from on its `# refs:` line, and a long piece
always does. It has to be the shot's newest frame, and the only picture on the line. A
shot that lists anything else is held back with the reason.

Each clip is saved as `output/clips/round-N/shot_NN.mp4` and plays on the board under
its frame. The clip length is the shortest the model offers that covers the shot.

Clips are made silent, so sound is added in the edit. To have a model that offers sound
add it, there are two ways:

- **In the brief.** Say you want clips with sound when you ask for the storyboard. The
  plan then carries `"clips_have_sound": true` under `project.audio` in `shots.json`.
- **After the plan is written.** Add `--sound` to the `sk generate` line.

Do not edit `shots.json` by hand to switch sound on. Once the plan is written, `run.json`
holds its hash, and an edited file fails `sk validate`. To change the plan itself, ask
Claude to write the storyboard again. A new plan gets its own run record.

Either way, the plan `sk generate` prints shows `generate_audio=True` for a model that
offers sound. Whether sound changes the price is up to the model: some bill more for it
and some bill the same. The model's page on fal says which.

## Pick the model

`--model` takes a Shotkit generator name or any fal model id.

| Name | Sends to | Kind |
|---|---|---|
| `flux` | `fal-ai/flux-2-pro` | still |
| `flux-3` | `blackforestlabs/flux-3/text-to-image` | still |
| `flux-3-edit` | `blackforestlabs/flux-3/edit-image` | still, takes up to 10 reference pictures |
| `nano-banana` | `fal-ai/nano-banana-2` | still |
| `seedream` | `bytedance/seedream/v5.5/text-to-image` | still |
| `ideogram` | `ideogram/v4.5` | still |
| `gpt-image` | `openai/gpt-image-2` | still |
| `kling` | `fal-ai/kling-video/v3/standard/image-to-video` | video |
| `seedance` | `bytedance/seedance-2.0/fast/image-to-video` | video |
| `hailuo` | `fal-ai/minimax/hailuo-02/pro/image-to-video` | video |

That table is `tools/fal-models.json`, checked against fal's model list on 2026-11-13,
with the two FLUX 3 entries added on 2026-12-01.
fal adds models often. Edit the file to change a default, or skip it and name any model:

```bash
~/.claude/shotkit-tools/sk generate --list "image-to-video"       # search fal's models
~/.claude/shotkit-tools/sk generate output/ --model kling/v4/image-to-video --prompts kling --yes
```

`--prompts` says which of Shotkit's prompt files to send to a model named by id.
Midjourney and Veo have no entry: fal's list had no model for them on that date.

A new model needs no change to Shotkit. Each fal model publishes the inputs it accepts.
Shotkit reads that and fills what applies: the prompt, the aspect ratio in whichever
form the model takes it, the seed from the prompt file, the reference pictures on the
`# refs:` line, and for video the start frame and the length.

## Options

| Option | What it does |
|---|---|
| `--shots shot_02,shot_04` | only these shots |
| `--sketches` | make the sketches from `prompts/sketches/` into `sketches/` |
| `--replace` | make a shot again when it already has a frame that has not been reviewed, or when an earlier round accepted it and there is a newer prompt |
| `--sound` | ask a video model that offers sound to add it, without changing `shots.json` |
| `--workers 3` | how many requests run at once |
| `--max-jobs 20` | the most requests one run may send. A plan over it sends nothing and says how many it would have sent |
| `--resend` | give up on a request an earlier run sent and never saved, and send the shot again. fal may bill both |
| `--yes` | send the requests |

## What it will not do

- **Spend without `--yes`.**
- **Replace a frame the critic has reviewed.** The critique records that file's hash. A
  shot that came back REVISE gets a new frame in the next round, after the prompts are
  revised.
- **Send more than you meant.** With `--yes`, a run stops before it sends anything when
  the plan holds more than `--max-jobs` requests, 20 unless you raise it.
- **Send anything it cannot write down.** The log, `output/generations.jsonl`, is opened
  before the first request. Each request is written there with its fal request id the
  moment it is submitted, and again with the saved file's hash.
- **Send a shot twice on its own.** If the connection drops, a result will not download
  or the key is refused, the request stays open. Run the same command again: it asks
  fal for the request it already sent and saves that. It sends the shot again only when
  fal says the request failed, finished with an error or is unknown. To give up on an
  open request yourself and send the shot again, add `--resend`; fal may bill both. One
  case is not covered: if the reply to the submit itself is lost, there is no id to ask
  for.
- **Send a file that is not this run's picture.** A `# refs:` entry must be a plain path to
  a picture inside the run folder: not hidden, not a link out of it, not an address. If
  one is not, the shot is skipped with the reason.
- **Write outside the run folder.** A round folder or a frame that is a link out of the
  run folder is skipped, with the reason, before anything is paid for.
- **Send your key anywhere but fal's queue.** An address in a reply or in the log is
  used only when it is on the queue's own host for that request, a request that carries
  the key follows no redirect, and a result is fetched over https.

## What you get, and what you do not

You get frames and clips that match the plan: raw material, and a fast way to see an
idea before anyone films or edits. You do not get a finished video. The clips are not
cut together, the on-screen text is not set on them, and nothing is graded or scored.
Finishing is editing work. WhyStrohm does that as a service, to the same plan, in your
brand. Write to [hello@whystrohm.com](mailto:hello@whystrohm.com) or see
[whystrohm.com](https://whystrohm.com).

## Keep the key out of git

- `.env` is in Shotkit's `.gitignore`. Add it to your project's too. `.env.example`
  shows the one line the file needs.
- Never paste a key into a chat, a prompt file or a brand lock.
- `tools/sk validate_no_secrets.py <folder>` scans a folder for keys before you share
  or commit it. It prints at most the first four characters of anything it finds.
- If a key was ever committed or shared, delete it at fal.ai/dashboard/keys and make a
  new one. Removing it from the file is not enough.
