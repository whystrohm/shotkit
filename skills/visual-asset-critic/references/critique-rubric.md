# Critique Rubric

The structured layer-by-layer pass. Use this as the checklist when reviewing a generated image.

## Layer 1. Brand Lock check

| Check | Pass | Soft fail | Hard fail |
|---|---|---|---|
| Palette | Image colors come from brand-lock palette | Colors close but slightly off | Colors not in palette at all |
| Mood adjectives | Image reads as the brand mood | Mood reads as adjacent (e.g. "calm" vs "neutral") | Image reads as a different mood (e.g. "energetic" when brief was "calm") |
| "Never" list | None of the items in the never list are present | One item in the never list shows softly | Multiple never-list violations |
| Aspect ratio | Matches `project.aspect` | Within a crop of the spec | Wrong aspect |

Hard fail on Brand Lock = REJECT or REVISE depending on whether prompt fix exists.

## Layer 2. Series Lock check

For a shot in a scene of a long piece, do not run this layer for the person, the place,
the props or the light. Log those once, under Continuity. Run it as written for a shot
with no scene.

| Check | Pass | Soft fail | Hard fail |
|---|---|---|---|
| Character anchor | All described features visible | One minor feature off (e.g. wrong shirt color) | Wrong person (different age/race/build than anchor) |
| Environment | Matches series_lock | Slight environment drift | Different environment entirely |
| Lighting direction | Matches series_lock | Lighting is right but slightly different angle | Lighting from wrong direction (continuity break) |
| Color grade | Matches series_lock | Slight tonal drift | Different color grade |

Hard fail on Series Lock = REJECT (continuity break) or REVISE if specific fix available.

## Layer 3. Shot Spec check

| Check | Pass | Soft fail | Hard fail |
|---|---|---|---|
| Framing | Matches spec (ECU/CU/MS/etc.) | One step off (e.g. MS instead of MCU) | Two+ steps off |
| Angle | Matches spec | Slight angle variation | Wrong angle (low when spec was eye-level) |
| Subject action | Matches `subject` description | Subject doing similar but slightly different action | Subject doing wrong action |
| Depth of field | Matches if specified | Slight DOF variation | Deep when shallow was specified |

Framing steps, tightest first: ECU, CU, MCU, MS, MLS, WS, EWS. A frame cut at mid-thigh is
MLS. Count steps along that list.

Soft fail = post-level fix or accept. Hard fail = revise.

## Layer 4. Composition check

| Check | Pass | Soft fail | Hard fail |
|---|---|---|---|
| Negative space for text | Reserved per spec | Reserved but tight | No reserved space, overlay won't fit |
| Subject placement | Matches rationale | Slightly off (subject in left-third vs right-third) | Subject blocks where text was meant to go |
| Eye-line | Looks where intended | Slight gaze direction off | Looking the wrong way |
| Headroom | Appropriate | Slightly tight or loose | Cropped at hairline / huge headroom |

Composition fails are usually prompt-level fixable. Re-roll with explicit composition language.

## Layer 5. Technical check

| Check | Pass | Soft fail | Hard fail |
|---|---|---|---|
| Hands | Anatomically correct | Slight finger weirdness | Six fingers, fused fingers, wrong joints |
| Eyes | Symmetrical, focused | Slight asymmetry | Wonky eyes, wrong reflections |
| Skin texture | Natural | Slightly plastic | Heavy AI plastic |
| Anatomy | Correct | Minor weirdness | Major anatomy errors |
| Background artifacts | Clean | Minor weirdness | Distorted text, melted objects, impossible geometry |

Technical hard fails are almost always **re-roll required**. The prompt was probably fine; the generator just produced a bad sample. Budget 2–3 re-rolls.

## Layer 6. Continuity check (if previous shots available)

| Check | Pass | Soft fail | Hard fail |
|---|---|---|---|
| Character match | Same person, same look | Slight drift | Clearly different person |
| Lighting continuity | Same direction, time of day | Subtle shift | Direction reversed, time of day jumped |
| Environment continuity | Same space | Slight environment drift | Different space |
| Color grade match | Identical | Subtle shift | Visibly different |

Continuity hard fails break the storyboard. REVISE with verbatim-anchor checks on the prompt.

### In a long piece

Compare against pictures, not memory: the lock picture of each lock the shot names, the
scene's master when the shot has `derives_from`, and the shots beside it in the cut that
belong to the same scene. A shot with no `derives_from` may list the scene's master as a
neighbour. A shot from another scene is not listed. Use the picture that stands now: the
lock's current picture and the master's newest frame. A master that is itself REVISE is
not a reference. The look lock's picture, when one exists, is looked at and is not listed
under `compared_to`.

| Check | Pass | Soft fail | Hard fail |
|---|---|---|---|
| Person against the lock picture | Same face, hair, build, clothes | A drift a viewer would not notice in the cut | A different person, or different clothes |
| A mark with a side | On the side the lock shows, or hidden by the framing | - | On the other side |
| Prop against the lock picture | The same object | Small change of size or wear | A different object |
| Place against the lock or the master | The same room, the same things in it | A thing moved | A different room, a window on another wall |
| Light against the master | Same source, same side, same hour | Level differs | Other side, other hour |
| Where each person is | The side and the place the scene gives | Slightly off | Changed sides or chairs with no shot of them moving |
| State | As the state table says for this scene | - | The earlier or later state |
| A person the shot names | In frame, or partly out of frame where the framing explains it | - | Missing |
| Words on a prop | The words the lock or the plan gives | - | Readable words that differ. Letters that cannot be read are Technical, not Continuity |

A mark or detail hidden by the framing is not a fail. The lock entry holds, the `note`
on that entry says what was hidden, and no issue is raised. A person partly out of frame
where the framing explains it is judged on what can be seen, noted on the entry the same
way. When the frame shows the correct new state, the lock entry holds and its note names
the state.

A soft fail is recorded with `"holds": true` and a `minor` issue. A hard fail is recorded
with `"holds": false` and a `major` issue that names the lock, even when a grade, a crop
or a flip would fix it. It is `blocking` only when no fix can be named short of making
the lock picture again. A `major` break makes the verdict REVISE. One cause is one issue:
the `note` on each `compared_to` entry says what differs, and the issue names both
pictures.

"When in doubt, ACCEPT" does not apply to identity. In doubt whether it is the same
person, place or prop: the entry does not hold, and the verdict is REVISE.

## From pass/fail to severity

The tables above grade each check as pass, soft fail, or hard fail. The JSON critique
records a severity instead, and the verdict is derived from those severities. Map them
this way, and only this way:

| Rubric result | Severity | Why |
|---|---|---|
| Soft fail on any layer | `minor` | Post can absorb it. `fix_type` is usually `post-level` |
| Hard fail that a crop or a grade fully fixes | `minor` | The fix costs nothing and loses nothing. `fix_type` is `post-level`. If the crop would lose something the shot needs, it is not a full fix. This row does not apply to Continuity in a long piece: a hard fail there is `major` |
| Soft fail that only a new picture would fix | `minor` | Severity follows what the viewer sees, not what the fix costs. Say `re-roll` in `fix_type` and leave it to the maker |
| Hard fail **with** a clear fix path | `major` | A prompt change or a re-roll resolves it |
| Hard fail on Brand Lock or Series Lock **with no** fix path | `blocking` | Nothing downstream recovers this |
| Any defect that makes the asset unusable | `blocking` | Same, regardless of layer |

## Aggregating verdict

The verdict follows from the severities. It is not a separate judgement:

| Severities present | Verdict |
|---|---|
| any `blocking` | REJECT |
| three or more `major` | REJECT |
| one or two `major` | REVISE |
| only `minor`, or none | ACCEPT (with post notes) |

`validate_critique.py` (in `~/.claude/shotkit-tools/`, or `tools/` in a clone) enforces exactly this table, so a critique that disagrees with
it fails rather than shipping. Earlier versions of this file counted hard fails and called
3+ a REJECT while the skill said "escalate at your discretion." Those two rules disagreed,
and the disagreement is the reason the threshold is now a number.

Soft fails are noted but don't change the verdict on their own. If you have three or more of
them, look again: a cluster of soft fails usually means one of them is really a hard fail
you talked yourself out of. If none is after the second look, the verdict stands, and
the `working` list says the frame was looked at twice.

## Speed bumps to remember

- **Don't critique what wasn't asked**, if the spec didn't call for cinematic mood, don't say "could be more cinematic"
- **Don't pile-on once verdict is set**, if you're rejecting, list the issues that drive the rejection; don't list every cosmetic concern
- **Be specific, always**, "lighting is off" is not a critique; "key light is camera-right but series_lock says camera-left" is
- **Cite the layer**, every issue gets tagged with which layer it falls under. This makes the fix path obvious
- **Distinguish prompt failure from generator failure**, if the prompt was fine and the generator produced garbage hands, that's "re-roll required", not "fix the prompt"
