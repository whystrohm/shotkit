# The Orchard: three scenes

An invented piece, made to show a long-form run from plan to reviewed frames. No such
film exists.

Three scenes, 14 shots, 78 seconds. A daughter comes home to get her father's yes to
selling the orchard, and the first frost of the year answers before he does.

## Open it

```bash
tools/sk board skills/long-form-architect/examples/the-orchard-three-scenes --serve --open
```

On the board:

- **Drawings** switches every shot between the drawing it was planned as and the frame
  it became.
- The scene bar jumps to a scene.
- **Locks** shows the picture and the sentence for each person, place and prop.
- Open a shot and read **Checks**. "Held against" lists the lock pictures, the master
  and the neighbouring shots the frame was compared with, and which of them it broke.

## What is here

| File or folder | What it is |
|---|---|
| `story.md` | The brief, who decided what, the story, the lines |
| `shots.json` | The plan at format 1.3: 3 scenes, 6 locks, 14 shots. 11 are to film, 3 are to generate. |
| `storyboard.md` | The same plan as a table per scene |
| `locks/` | The picture for each person, place and prop lock, five in all. The look has no picture. `locks/superseded/` holds the three that were made again. |
| `frames/round-1/`, `frames/round-2/` | 14 stills in round 1 and 13 in round 2, 1600 px wide. Shot 001 was accepted in round 1 and not made again. |
| `critiques/round-1/`, `critiques/round-2/` | One review per frame, at critique format 1.2 |
| `run.json` | Pins the plan and the brand lock by hash |

## How it was made

1. **Planned** with `long-form-architect`: the questions, the story, the scenes, the
   coverage, the locks.
2. **Drawn.** The board drew every shot as a panel from the plan. The piece could be
   read in order before a picture existed.
3. **Pictures.** An outside image model made the five lock pictures and then a still
   for each shot, working from the plan and the drawings. Shotkit did not generate
   them. Eleven of these shots are to be filmed, so their stills stand in for the shoot:
   the crew sees each frame first.
4. **Reviewed**, each round by a reviewer that did not make the pictures, with
   `visual-asset-critic`. Each review names the pictures it compared the frame with and
   records their hashes.
5. **Made again** where the review said so.

No prompt file is part of this run. That is why every review has `prompt_ref` null and
a confidence of MEDIUM at most: the reviewer had the plan and the pictures, not the
prompt.

## What the reviews found

| Round | Frames | Accepted | Sent back | Comparisons recorded |
|---|---|---|---|---|
| 1 | 14 | 10 | 4 | 54 |
| 2 | 13 | 9 | 4 | 54 |

The two rounds had different reviewers, so the counts are not a score to compare. What
changed between them is in the records. The records do not name a reviewer.

The round 1 reviews are recorded at critique format 1.2, which was written after that
review was done. Each record carries the date it was written at 1.2, not the date of
the review. Their comparisons point at `locks/superseded/`, because those are the lock
pictures the round 1 frames were held against.

**Round 1 sent back four frames, all for continuity:**

- 003 and 004: the darn on Tomas's jumper is on his right elbow. His lock picture has
  it on the left.
- 010: Mara stands at the window. The master has her by the door, and no shot shows
  her cross the room.
- 012: the letterhead is on the other corner of the sheet, and the lamp is on the other
  side of it.

Each of these is a good picture on its own. Each fails only when it is held against a
lock picture or the scene's master.

**Between the rounds** three lock pictures were made again (Mara, Tomas, the letter),
then thirteen frames. The letter was planned folded in three. It was changed to lie
open and flat so its face could be the same in every shot, and the plan's words were
changed to match.

**Round 2:** none of the four round 1 breaks is left. The darn went with the lock: the
new picture of Tomas shows no darn on either elbow. His sentence still says "a darned
elbow" and names no side, which breaks the planner's own rule that a detail on one side
is named with its side. It is left as it is, because the plan is pinned by hash and
every review names it. The review found four others:

- 002: the house and the last light are on the left of the screen. The scene gives them
  on the right, and shot 001 has them there.
- 005: framed from mid-thigh. The plan asks for a medium close-up.
- 006: the hand on the letter is slim and clean. It is not the hand in Tomas's lock.
- 010: the window is a different window from the one in the master and in shot 009.

Ten of the fourteen shots stand accepted. Four are to be made again. The board's next
step says which.

## Check it

```bash
tools/sk validate skills/long-form-architect/examples/the-orchard-three-scenes
```

This recomputes the hash of each frame, and of each lock picture and master the latest
review of a shot compared it with. Change one lock picture, or put a new one in its
place, and every frame accepted against the old one fails until it is reviewed again.
