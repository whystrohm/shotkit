# Sketches: every shot in pencil before any frame

After the lock pictures, every shot is sketched. The user reads the whole piece as
pencil panels, in order, and every miss is fixed while it costs one cheap picture.
Then each frame is made from its approved sketch, so the photograph lands on the
pencil lines.

Tested on a 14-shot piece in three scenes (2026-12-01): with the lock pictures sent as
references, the same two faces and the same kitchen held across the panels. Five of
fourteen missed in round 1. Each miss is a rule below.

## Files

```
output/
  prompts/sketches/round-N/<generator>.txt   one prompt per shot, # shot_NNN headers
  sketches/round-N/shot_NNN.<ext>           the sketch
  critiques/sketches/round-N/shot_NNN.critique.json   its check
  prompts/round-N/<generator>.txt           the frame prompts, each naming its sketch
```

A sketch round is made with `sk generate output/ --model flux-3-edit --prompts flux
--sketches`, from `prompts/sketches/round-N/flux.txt`. A frame round is the same command
without `--sketches`, from `prompts/round-N/flux.txt`. Critiques name the generator
`flux`.

## The sketch prompt

Write it from the plan alone, in this order, one paragraph each:

1. The style line. The same words on every sketch of the piece, for example: "A rough
   pencil storyboard sketch on plain white paper: loose graphite lines, quick
   hatching, one single panel with a thin hand-drawn border, wide 16:9 panel. It is a
   drawing, not a photograph." A brand can set its own style line.
2. The shot: framing in words, angle, lens, setup, then the shot's subject, then who
   is on which side of frame.
3. The headcount: "Only one person in the panel: Mara, drawn once. No one else." With
   two: "Exactly 2 people in the panel: Tomas and Mara, each drawn once." With none:
   "No people in the panel." Without it, a person in the references is drawn twice.
4. Each character's state for this scene: "In this scene, Mara wears her father's
   spare green wax coat over the navy coat."
5. Where: the place lock's sentence and the scene's light, "shown with hatching only".
6. The references, by number: "image 1 is Tomas; image 2 is Mara; image 3 is The
   kitchen. Draw these same people and this same place in pencil, so they are
   recognisable from panel to panel. Use the references for faces, clothes and the
   place only. The framing comes from this prompt, not from the references."
7. The end line: "Black graphite on white paper only: no colour and no tint anywhere,
   even where the reference photographs have colour. No text, no labels, no numbers,
   no arrows."

Header lines:

```
# shot_004
# refs: locks/lock_tomas.png, locks/lock_mara.png, locks/lock_kitchen.png
# params: resolution=2k
```

`# refs:` lists the lock pictures of the people, then the place, then any prop in the
shot. The order is the order the prompt numbers them in.

A picture sets the framing more strongly than the words do. A shot that looks out of a
place, through its window or its door, gets no picture of the inside: send no place
reference, describe the view first, and say only the edges of the frame show. In the
test, a view through the kitchen window came back as the kitchen twice while the
kitchen picture was sent.

## The check

Each sketch gets a critique in `critiques/sketches/round-N/`, in the critic's format.
Hold it against:

- **Headcount.** Each person in the shot appears once. A doubled person is blocking.
- **Framing.** The shot size and angle the plan asks for. A wide where the plan asks
  for a close-up is major.
- **The faces.** Each person reads as the lock picture, and as the same person as in
  the other panels of the scene.
- **The place.** The fixed things of the place lock are where they were: the window,
  the range, the lamp.
- **Scene states.** A costume or prop that changes by scene is in its state for this
  scene.
- **Medium.** Pencil, not a photograph, with no colour tint.

ACCEPT moves the shot on. REVISE names the fix as a change to the prompt rule, not to
one prompt, so the next round and the next piece do not repeat it.

## Remaking the misses

Write the revised prompts of the misses only into `prompts/sketches/round-N+1/` and run
the sketch command again. A sketch approved in any round is not made again unless you
add `--replace`.

## The frame from the sketch

```
# shot_004
# refs: sketches/round-1/shot_004.jpg, locks/lock_tomas.png, locks/lock_mara.png, locks/lock_kitchen.png
# params: resolution=2k
Image 1 is a pencil storyboard sketch. Turn it into a photograph. The sketch is the
layout and must be followed line for line: keep the exact framing, camera angle and
horizon, and keep every figure and object where the pencil lines are, at the same size,
in the same pose. Do not move, resize or re-pose anything. Replace the pencil and paper
with a real photograph.
<the look lock>
<the shot>
<where, the hour, the light, the weather>
<each character's lock sentence and scene state>
Image 2 is Tomas. Image 3 is Mara. Image 4 is The kitchen. Use those images for faces,
hair, clothes and the place only; do not copy their framing, pose or background.
```

The sketch is always image 1 and always the newest approved round. A shot to film
keeps its sketch as the crew's picture, and its frame stands in until the shoot.
