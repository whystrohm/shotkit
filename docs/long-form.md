# Trailers, films and scenes

Shotkit plans short videos in beats. A piece that runs minutes is different. It has
scenes, the same people and places come back, and it is made over days. From this
version Shotkit plans those too.

This page covers what is in the repo today: the planner, the plan format and its
checks. What is still to come is listed at the end.

## Start

In Claude Code:

```
/shotkit plan a two-minute trailer from the script in script.md
```

or

```
/shotkit a three-minute short film about a woman who comes home to sell her father's orchard
```

Shotkit treats a brief as long when it names a trailer, a film, a scene with dialogue,
an episode, a documentary, a brand film or a music video, when it asks for more than
about 90 seconds, or when it points at a script.

## It asks first

A short video gets sensible defaults and no questions. A long one gets questions, one
at a time, because a wrong guess costs days:

1. What is it?
2. How long?
3. Is there a script?
4. Where do the pictures come from: a shoot, footage you have, a generator, or a mix?
5. Who is in it, and where?
6. Do people speak on camera?
7. Is there music?
8. What should it look like?
9. Where will it be shown?
10. What is fixed?

It skips whatever the brief or your files already answer. Most briefs need three or
four. Every answer is kept in `story.md`, marked given, asked or assumed.

## Three stops

| Stop | You see | You say |
|---|---|---|
| 1. The story | One sentence, half a page, and the people | Yes, or what to change |
| 2. The count | Sections with times, the scene list, how many shots, how many to film and to generate | Yes, or make it shorter |
| 3. The board | Every shot as a drawn panel, in order | What to do next |

Nothing has been generated or filmed by stop 3, and nothing has cost anything.

## What a long plan holds

**Scenes.** A scene is one place at one hour, with one light. Every shot except a card
belongs to a scene and inherits its light.

**Coverage.** A scene with people talking is planned from several camera positions: a
master that shows everyone, a pair of over-the-shoulder shots, a close shot of each
person, an insert of what matters. Each shot says which it is.

**Locks.** Every person, place and prop that comes back gets a lock: one fixed
sentence, and later one approved picture. Every shot that shows the thing names the
lock. This is what keeps a face the same from the first shot to the last.

**A source for every shot.** To film, your own footage, to generate, or drawn. A shot
to generate says why it could not be filmed.

**Lenses.** Three focal lengths for the whole piece, four at most.

**Lines.** Every spoken line is written once, and each shot that carries one says
whether the mouth is on camera.

## Planning a real shoot

A long plan is also a shoot plan. Shots to film are marked To shoot on the board. The
shots that cannot be filmed (the weather, the crowd, the place that is gone, the view
from the air) are marked To make, each with its reason. You can read the whole piece
as drawn panels before a camera or a generator is involved.

## The files

```
output/
├── story.md                 the brief and who decided what, the story, the lines
├── storyboard.md            by scene, then by shot
├── shots.json               version 1.3, with scenes and locks
├── run.json
└── brand-lock.snapshot.md
```

A worked example is in
[`skills/long-form-architect/examples/the-orchard-three-scenes`](../skills/long-form-architect/examples/the-orchard-three-scenes):
an invented piece in three scenes, 14 shots, 11 to film and 3 to generate.

## The checks

`sk validate output/` checks a long plan for:

- a shot in a scene that does not exist
- a shot in no scene, when `project.form` is `"long"` and the shot is not a card
- a shot that shows a lock that does not exist
- coverage that points at a master in another scene
- a lens outside the piece's set
- a line on camera too long for its shot (warning)
- a scene with no shot that shows where everyone is (warning)
- an over-the-shoulder shot with no partner (warning)

## What the planner knows

The skill carries six short reference files. They are plain text and worth reading:

| File | Holds |
|---|---|
| `intake.md` | The questions, and when not to ask |
| `forms.md` | How a trailer, a short film, a scene, an episode and others are built |
| `coverage.md` | Camera positions, sides, lenses, one light per scene |
| `continuity.md` | Locks, states, story time |
| `making.md` | The order of work, drafts and takes, cost, the cut |
| `faults.md` | What gives a generated picture away, for the review |

The numbers for trailers come from our own frame-by-frame measurement of seven
released trailers. The other forms carry no numbers yet.

## The board for a long piece

- Shots are grouped by scene. Each scene shows its hour, its light, who is in it and
  on which side.
- Each card shows the camera position and lens, and the spoken line with a mark when
  the mouth is on camera.
- A shot to film reads To film. It needs no prompt and is not counted as work for a
  generator.
- **Locks** lists every lock with its sentence and its picture. A lock's picture is
  the file the lock's `image` names, or `locks/<lock id>.png` in the run folder.
- The next step follows the order that holds a long piece together: the lock pictures,
  then a pencil sketch of every shot, then the frames from the sketches, then the
  check. The sketches can be skipped, and then it is each scene's master, then the
  rest of the shots.
- With shots to film, the board also offers to turn their sketches into frames, so
  the crew sees each picture before the shoot.

## Sketch first

After the lock pictures, every shot is sketched in pencil, with the lock pictures as
references, so the same faces and the same places hold from panel to panel. You read
the whole piece as sketches before a single frame is made.

- Each sketch is checked against its shot: who is in it and how many times, the
  framing, the faces against the lock pictures, the place.
- Only the sketches that missed are made again. A miss costs one picture.
- Each frame is then made from its approved sketch and the same lock pictures, so the
  photograph lands on the pencil lines.
- On the board, a sketch stands in for the frame until the frame arrives. Each card
  says whether its sketch is to check, to remake or approved. The shot's panel shows
  every sketch round with what its check said. Once frames exist, the Drawings switch
  shows each shot as its newest sketch.

```
sk generate output/ --model flux-3-edit --prompts flux --sketches   # the sketches
sk generate output/ --model flux-3-edit --prompts flux              # the frames
```

Files: `prompts/sketches/round-N/`, `sketches/round-N/`, `critiques/sketches/round-N/`.
The rules for the sketch prompt and its check are in
[`skills/long-form-architect/references/sketches.md`](../skills/long-form-architect/references/sketches.md).

Tested on one 14-shot piece. Pieces with many more shots have not been run yet.

## Prompts for a long piece

A short video repeats one environment and one light in every prompt. A long piece cannot:
the place and the light change from scene to scene. So a shot that belongs to a scene is
held by its locks instead.

- A still's prompt carries the sentence of every lock it names, word for word, or passes
  that lock's picture. The pictures passed are listed on a `# refs:` line.
- It carries its scene's light word for word, or starts from a frame of the same scene.
  A place lock shows the place at one hour only.
- A lock in a new state says the state. The lock picture shows the thing before the
  change.
- Coverage starts from its master's frame and says what the camera does.
- A clip starts from an approved still and says what moves. It does not describe the
  person, the place or the light again.
- Lock pictures have prompts of their own, in `prompts/locks/`. Each carries its lock's
  sentence and the look.
- `# Scenes: scene_02` in a file's header makes it a full pass for that scene, so the
  piece can be made scene by scene.

`sk validate` checks these, some as errors and some as warnings. It does not check that
a still was approved, or that a clip leaves the light out. `visual-prompt-forge` has the
detail.

## The continuity check

A frame in a long piece is reviewed against pictures: the lock picture of every lock it
names, its scene's master when the shot has `derives_from`, and the shots beside it in
the same scene. The review writes what it compared
and whether each one holds into the frame's critique (`compared_to`, critique format
1.2), with the hash of each picture.

- A lock that does not hold needs a written Continuity issue, so the frame cannot be
  accepted.
- In a plan with scenes, a shot in a scene cannot be accepted without being compared
  with every lock it names that has a picture on disk, and with its master when it has
  `derives_from` and the master has a frame. A shot that names no locks, or a lock with
  no picture yet, owes no comparison.
- The comparison is with the picture that stands now: the lock's current picture and the
  master's newest frame. If a lock picture or a master is made again, every frame
  accepted against the old one fails the check until it is reviewed again.

## Not in this version yet

These are planned and not built.

- Several takes of one shot, side by side, with one picked.
- Switching a shot off, with the running time following.
- A review record for a lock picture itself. Today a person approves it by eye.
- Adapters written for long-form work, generator by generator.
- The cut: clip order, music timing and an edit list for a long piece.
- `generate.py` does not read `prompts/locks/`. Lock pictures are made outside it.
- `sk validate` does not check `prompts/sketches/` or `critiques/sketches/` yet.
- A shot list sorted for the shoot. The export is in the order of the cut.
- The board's Markdown copy for a long piece. It leaves out scenes, locks and
  `compared_to`.
