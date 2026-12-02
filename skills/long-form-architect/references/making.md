# Making: the order of work, and what it costs

This is the order that holds a long piece together. Each step ends at a gate. Nothing
moves on until its gate is passed.

## The order

| # | Step | Gate |
|---|---|---|
| 1 | Intake and story | The user says yes to the story in half a page |
| 2 | Sections, scenes, the shot count | The user says yes to the length and the count |
| 3 | The look, on three test stills | The user picks by eye |
| 4 | Locks: people, places, props | Each lock is approved at full size |
| 5 | A pencil sketch of every shot, from the lock pictures (`references/sketches.md`) | Each sketch is checked; only the misses are remade |
| 6 | The frames, each from its approved sketch | Each frame passes the continuity check |
| 7 | The board as a storyboard | The user reads the whole piece as stills, in order |
| 8 | Draft clips, three takes a shot | One take is picked per shot |
| 9 | The rough cut, on the music | The user watches it at the size the audience will |
| 10 | Full renders of the picked takes only | The cut is locked first |
| 11 | The finish: one colour pass, grain, sound | A reviewer who did not make it watches at full size |

Steps 1 to 7 cost little or nothing. A piece that is wrong is found there, and most of
it in step 5, where a miss costs one sketch. Without sketches, step 5 is the scene
masters and step 6 the rest of each scene as edits of its master.

## Where each picture comes from

Every shot has one source: `missing` (to be filmed), `own` (footage that exists),
`generate`, or `design` (type and graphics). Plan the real shoot first. Generate what
cannot be filmed: the place that no longer exists, the weather, the crowd, the shot
from the air. Mark each generated shot with why it could not be filmed.

## Stills carry the look. Clips carry the motion.

- The look paragraph goes on stills.
- A clip starts from an approved still. Its prompt says what moves, in what order, how
  many times, and what the camera does. It does not describe the place, the light or
  the person again. Describing them again invites the generator to redraw them.
- One action and one camera move per clip.
- Ask for real speed in words. Generators drift toward slow, even movement.
- People do a job: carry, pour, tie, walk, count. Nobody stands and looks at the lens.

## Colour goes on last

Ask the generator for the light and the weather. Leave the grade to the finish. A
grade written into the prompt gets painted onto skin and cloth, and every frame turns
into the same lit pose. One colour pass over the whole cut is also what makes separate
clips read as one film. Order in the finish: match the clips, the look, a slight
soften, grain last. Never sharpen.

## Speech

- A line on camera needs the mouth to match. Keep such lines short, one speaker per
  clip, and plan the clip longer than the line.
- A generator that speaks may give a different voice in each clip. Record or make the
  final voice once per person and fit it to the picture.
- Most lines in a trailer are heard over other pictures. That is cheaper and reads
  as more real.

## Drafts, takes and full renders

- Make cheap drafts first. Three takes of a shot is a good number. Keeping several takes
  of one shot side by side and picking one is planned and not built. See "Not in this
  version yet" in `docs/long-form.md`.
- Pick one on what happens in it and how it is framed. Drafts are soft. That is
  expected.
- Render only the picked take in full. If the generator can render the same draft
  again in full, use that. A fresh full render is a different take.
- After two misses of the same kind, change the idea, not the wording.
- A refused prompt is reworded. It is never sent again unchanged.
- Download a result when it is ready. Links expire.

## Cost

Say what will be sent before spending. Shotkit prints the number of requests and a link
to the generator's price page. It does not print a price or a total. Read the price on
that page. Nothing is sent without a yes. Write every request to the run's log with the
generator's own request id. Shots times takes times seconds, at the price on that page,
is the cost of the clips. Say the count at step 2, when the shot count is set.

`generate.py` is not used for a long piece yet. It cannot send the pictures a prompt
lists under `# refs:`, so it refuses such a block, and it does not read
`prompts/locks/`. See "Not in this version yet" in `docs/long-form.md`.

## The cut

- Choose the music before the fast parts are cut. Measure its beats, its build and its
  loudest point. Put cuts on beats.
- Switching a shot off without deleting it, with the running time following, is planned
  and not built. See "Not in this version yet" in `docs/long-form.md`.
- If a scene fails its gate, cut the scene. A shorter piece that holds is better than
  a full one with a broken minute.

## The record

The run keeps: the brief and who decided what, the story, every prompt, every request,
every verdict with its reason, which take was picked, and each version of the cut. It
is enough for another team to repeat the work.
