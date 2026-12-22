# Export: stills, a deck and a rough cut

A finished board is a plan. Export turns it into files you can use the same day: stills
to post, a deck to present, a rough cut to play, and the lists a crew and an editor work
from.

![Six carousel stills at 4:5 above two slides of the deck, all from the Brightdock example](images/export.jpg)

*From the bundled example. Brightdock is not a real product.*

## The short way

On a live board, press **Export** and then **Make**. The file downloads and is also saved
in `output/export/`.

```bash
~/.claude/shotkit-tools/sk board output/ --serve --open
```

Or ask Claude: "export the stills", "export the deck", "export the rough cut".

Or run it yourself:

```bash
sk export output/                 # everything this computer can make
sk export output/ stills          # only the stills
sk export output/ deck            # only the deck
sk export output/ cut --music track.wav
sk export output/ edit            # the shoot and edit files
```

## What you get

| File | What it is | What it needs |
|---|---|---|
| `export/stills-9x16/shot_01.png` and so on, plus `export/stills.zip` | One image per shot with its on-screen text on it. A tall plan also gets a 4:5 set, which is the size a feed carousel uses. | Chrome, Edge, Brave or Chromium |
| `export/storyboard.pptx` | A deck to present and to work from: a cover, the scene breakdown, a picture-and-script slide per shot, the script sheet, and the brand lock. Every word is text you can edit, and every slide has speaker notes. It opens in PowerPoint, Keynote and Google Slides. | Nothing. |
| `export/rough-cut.mp4` | The shots in order as one video. Each runs for its planned length, and the text comes in and out at its planned times. | `ffmpeg`, and a browser for the text |

### The deck

The deck is set in the brand lock's colours and typefaces, with a mono face for labels.
The typefaces are named on every line of text, so they show wherever they are installed;
Google Slides has most Google Fonts built in. Without them the app uses a near match.

- **Cover.** The title, one line on what the film is, the running time, scenes, shots and
  sizes, and a frame bleeding off the right.
- **Scene breakdown.** Consecutive shots with the same beat are one scene. Each scene gets
  its number, time range, name, a line on its purpose, and its frames.
- **One slide per shot.** The frame at the plan's aspect, the shot number, the camera
  (scene, size, angle, move), what we see, then ON SCREEN (the line, boxed), VOICEOVER,
  PICTURE in plain words (your photo and its file name, generated and by what, or to
  shoot), CUT (the move and how it joins the next shot) and NOTES (the check's verdict and
  main note, why the picture was picked, what is weak). A bar along the bottom shows the
  whole running time with this shot lit. The speaker notes carry everything in full.
- **Script sheet.** On the brand's light colour, so it prints: one row per shot with its
  time, a thumbnail, the line on screen, the voiceover and a note. A zero-length optional
  shot is listed here, marked optional, and gets no slide of its own unless it has a frame.
- **Brand lock.** The palette, the typefaces and the series lock.

The deck works on a plan with no frames at all. A shot with no frame gets a drawn panel
that says what is left to do (to shoot, to make), so you can present a concept before
anything is generated. A frame is cropped to fit, not cut: reset the crop in the app to
see the whole picture.

Not sure what this computer can make? `sk doctor` says whether it found a browser and
`ffmpeg`.

## For the crew and the editor

`sk export output/ edit` writes three plain files to `export/edit/`, and `export/edit.zip`:

| File | Who it is for | What is in it |
|---|---|---|
| `shot-list.csv` | Whoever shoots it | One row per shot in a crew's words: close-up, eye level, push in, shallow focus. In and out as timecode, what we see, the line on screen, the voice, the sound. |
| `text.srt` | The editor | Every on-screen line at its planned time, as subtitles. Import it into Premiere, Resolve, Final Cut or CapCut and the text track is already timed. |
| `cut.edl` | The editor | The cut as an edit decision list (CMX 3600), one event per shot, 30 frames a second, starting at 01:00:00:00. Relink it to the frames and clips and the timeline is laid out. |

The plan stores a shot as `CU`, `eye-level`, `push`. The shot list spells those out,
because a crew reads "Close-up, eye level, push in" and an editor reads timecode.

Pick other sizes with `--size`: `9x16`, `4x5`, `1x1`, `16x9`, `3x4`, `2x3`. A size that is
not the plan's own is cropped from the centre of the frame, so check that nothing
important sits at the edge.

## Send only what was approved

`sk export` makes drafts. It uses the newest file for each shot, so you can look at a deck
while half the shots are still open. When the work is going to a client or an editor, use
these two instead:

```bash
sk approve output/ --by "Dana Reyes" --what delivery   # a person has looked at all of it
sk deliver output/                                     # the deck and the editor's files
sk deliver output/ deck edit cut stills                # or name what you want
```

The approval needs a picture or a clip for every shot, and a check that accepted every
picture. No check watches clips, so the approval says that person watched each one, and
the command lists them. If a frame, a clip, the plan, the on-screen text, the brand lock or
the list of your own media changes after that, the approval ends and `sk deliver` refuses
until someone approves again. A shot can have one clip in its newest round, so there is no
doubt which one was watched.

The result is one folder in `export/deliveries/`:

| File | What it is |
|---|---|
| `storyboard.pptx`, `edit/`, `rough-cut.mp4`, `stills-*/` | What you asked for |
| `frames/`, `clips/` | The approved files, when the editor's files are there, so the edit list finds them |
| `delivery.json` | Who approved, when, and the hash of every source and every file. It leaves out the approval's note, your prompts and the paths on your computer |
| `SHA256SUMS` | The same hashes, for `shasum -a 256 -c SHA256SUMS` |

The deck is made to be sent. A deck from `sk export` carries the team's notes, on the slides
and under them: what the critic said, what was flagged, why a picture was picked and what it
was picked over. A deck from `sk deliver` leaves those out and keeps the plan's own words,
such as why each shot is there. Read those before you send it.

An optional shot with no picture and no clip is left out of every file. The shots after it
move up, so the deck, the cut, the subtitles and the edit list all run the same length. The
shots keep their numbers, and `delivery.json` names the one that was left out.

Pictures and clips go out as they are, byte for byte. Some generators write the prompt into
the file itself, so check that first if your prompts are private.

Send the whole folder. Whoever gets it can check it with
`sk deliver --verify <folder>`. `sk deliver output/ --check` says whether a run is ready
and writes nothing.

Two limits. It proves which frames and clips went in, and not that anyone has looked at the
finished deck or cut, so open those before you send them. And the hashes show that a file
changed, not who changed it: this is a record, not a signature.

## How the text is drawn

The board's own page draws each still. The export tool opens that page in a browser
with no window and photographs one shot at the exact pixel size. A still and the rough
cut therefore carry the type you see on the board: the same font, size, emphasis and
position. Move a line on a live board and the next export moves with it. The deck keeps
its words as text instead, so you can edit them.

The brand's typefaces load from Google Fonts, so the first export needs a connection.
Offline, type falls back to your system fonts.

## What a rough cut is, and is not

It is a file you can play, send and judge the pacing from. It is made with hard cuts.

- A shot with a clip plays the clip, cut to the shot's length.
- A shot with only a frame holds the frame. There is no motion on stills.
- Clip sound is left out. `--music` lays one track under the whole cut and fades it out.
- A shot with neither a clip nor a frame is left out, and the report names it.

For the finished video, take the clips, `shots.json` and `text-overlays.json` into your
editor. See [Connecting to video pipelines](connecting-to-video-pipelines.md).

## What it does not do

- It does not change anything outside `output/export/`. The pinned plan stays as it was.
- It does not send anything anywhere. The browser and `ffmpeg` run on your computer.
- It does not add a Shotkit line to your files.
