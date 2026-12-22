#!/usr/bin/env python3
"""
Validate the prompt files visual-prompt-forge writes.

The forge documents four hard rules and a quality-bar checklist, and until this file
existed every one of them was enforced by a model remembering to check its own work.
That is not a small gap. Rule 3, series_lock anchors appear verbatim in every prompt,
is the rule that produces visual consistency across a series, and it is also the
easiest one in the kit to break by paraphrasing while writing fluent prose. A careful
pass over a seven-shot storyboard drifted on it seven times out of seven with every
other validator green.

Checks:
  1. The header block names the storyboard, generator, aspect, brand-lock, run, round.
  2. The generator is an id in the capability matrix.
  3. The header aspect matches project.aspect in shots.json.
  4. No shot's prompt exceeds that generator's max_prompt_words ceiling.
  5. Every shot block names a shot that exists. A full pass covers every shot; a
     revision file covers a subset.
  6. Rule 1: no on-screen text content appears in any prompt. Text is composited.
  7. Rule 3: series_lock environment, lighting, and color_grade appear verbatim.
     The character anchor is a warning, because a shot with no person in it can
     legitimately omit it.
  8. No duplicate shot blocks in one file.
  9. Long form. A shot that belongs to a scene is held by its locks, not by the
     series_lock: the place and the light change from scene to scene. Its prompt
     carries the sentence of every lock it names word for word, or lists that lock's
     picture under `# refs:`. It carries the scene's light word for word, or starts
     from a frame of the same scene. A lock in a new state says the state. A clip
     starts from a still and does not describe the person again.
 10. Lock pictures have prompts too, in prompts/locks/. Each carries its own lock
     sentence and the look.

Block format. A block opens with `# shot_NN, ...`. The comment lines under it are
annotations and never count as prompt text: `# params: ...` for generator parameters,
`# fix [...]` in a revision file, `# variant: ...` for a variant template, and
`# covers: shot_03, shot_04` for a multi-shot sequence that renders more than one shot
in one block, and `# refs: locks/lock_mara.png, frames/round-1/shot_003.png` for the
pictures passed to the generator with the prompt, in the order they are passed. A second `# shot_NN` line always opens a new block, so parameters written
as `# shot_01, params: ...` read as a duplicate block, and the error says so.

Overrides. A shot whose `environment_ref` or `lighting_ref` is not the series_lock
default is an override. That shot's prompt has to carry the override text verbatim
instead of the series_lock anchor. An override that names another series_lock key,
such as `series_lock.lighting`, is resolved to that key's text.

Usage:
    python tools/validate_prompts.py <output-dir>
    python tools/validate_prompts.py <output-dir>/prompts/round-1/flux.txt
    python tools/validate_prompts.py --examples
    python tools/validate_prompts.py --selftest
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from _shotkit import REPO_ROOT, capability_map, load_json

WORKED_RUN = REPO_ROOT / "skills" / "visual-asset-critic" / "examples" / "worked-run"

SHOT_HEADER = re.compile(
    r"^#\s*(?:revision\s+of\s+)?(shot_\d{2,3})\b(.*)$", re.IGNORECASE
)
COMMENT = re.compile(r"^\s*#")
COVERS = re.compile(r"^#\s*covers\s*:\s*(.+)$", re.IGNORECASE)
REFS = re.compile(r"^#\s*refs\s*:\s*(.+)$", re.IGNORECASE)
LOCK_HEADER = re.compile(r"^#\s*(?:revision\s+of\s+)?(lock_[a-z0-9_]{1,40})\b(.*)$")
REF_LOCK = re.compile(r"^locks/(lock_[a-z0-9_]{1,40})\.(?:png|jpe?g|webp)$")
REF_FRAME = re.compile(r"^frames/round-[0-9]+/(shot_\d{2,3})\.(?:png|jpe?g|webp)$")
SHOT_ID = re.compile(r"shot_\d{2,3}")

HEADER_FIELDS = ("Storyboard", "Generator", "Aspect", "Brand-lock", "Run", "Round")

# series_lock keys that describe every frame, so every prompt has to carry them.
UNIVERSAL_ANCHORS = ("environment", "lighting", "color_grade")


def parse_blocks_detailed(
    text: str, lock_blocks: bool = False
) -> tuple[dict[str, str], list[dict]]:
    """
    Return (header fields, blocks). Each block: shot_id, header rest, body, covers, refs.

    With lock_blocks, a block opens with `# lock_<name>` and shot_id holds the lock's id.
    That is only read in prompts/locks/, so a comment about a lock in a shot file stays
    a comment.
    """
    header: dict[str, str] = {}
    blocks: list[dict] = []
    current: dict | None = None
    opener = LOCK_HEADER if lock_blocks else SHOT_HEADER

    for line in text.splitlines():
        m = opener.match(line)
        if m:
            current = {"shot_id": m.group(1), "rest": m.group(2), "body": [],
                       "covers": [], "refs": []}
            blocks.append(current)
            continue
        if current is None:
            hm = re.match(r"^#\s*([A-Za-z-]+)\s*:\s*(.+?)\s*$", line)
            if hm:
                header[hm.group(1).strip()] = hm.group(2).strip()
            continue
        cm = COVERS.match(line.strip())
        if cm:
            current["covers"].extend(SHOT_ID.findall(cm.group(1)))
            continue
        rm = REFS.match(line.strip())
        if rm:
            current["refs"].extend(r.strip().strip("`") for r in rm.group(1).split(",") if r.strip())
            continue
        if not COMMENT.match(line):
            current["body"].append(line)

    for block in blocks:
        block["body"] = "\n".join(block["body"]).strip()
    return (header, blocks)


def parse_blocks(text: str) -> tuple[dict[str, str], list[tuple[str, str]]]:
    """Return (header fields, [(shot_id, prompt body)])."""
    header, blocks = parse_blocks_detailed(text)
    return (header, [(b["shot_id"], b["body"]) for b in blocks])


def expected_anchor(shot: dict, series: dict, key: str) -> tuple[str | None, str]:
    """
    The text a shot's prompt has to carry for one anchor, and where it came from.

    environment and lighting honour a per-shot override in environment_ref or
    lighting_ref. color_grade has no per-shot ref, so it is always the series value.
    """
    default = f"series_lock.{key}"
    ref = shot.get(f"{key}_ref") if key in ("environment", "lighting") else None
    if not ref or ref == default:
        return (series.get(key), f"series_lock {key}")
    if ref.startswith("series_lock."):
        return (series.get(ref.split(".", 1)[1]), f"{key}_ref override ({ref})")
    return (ref, f"{key}_ref override")


def long_form(shots_data: dict) -> dict | None:
    """The scenes and locks of a plan that has scenes, keyed by id. None for a short plan."""
    scenes = [sc for sc in shots_data.get("scenes") or [] if isinstance(sc, dict) and sc.get("id")]
    if not scenes:
        return None
    # story_order counts only when every scene has one. A partial set mixed with list
    # position would put a state in the wrong scene.
    numbered = all(isinstance(sc.get("story_order"), (int, float)) for sc in scenes)
    order = {
        scene["id"]: scene["story_order"] if numbered else index + 1
        for index, scene in enumerate(scenes)
    }
    return {
        "scenes": {sc["id"]: sc for sc in scenes},
        "order": order,
        "locks": {lk["id"]: lk for lk in shots_data.get("locks") or []
                  if isinstance(lk, dict) and lk.get("id")},
        "shots": {sh["id"]: sh for sh in shots_data.get("shots") or [] if sh.get("id")},
    }


def lock_state(lock: dict, scene_id: str, lf: dict) -> tuple[str | None, str | None]:
    """
    The state a lock is in during a scene, and the scene where that state began.

    State follows story time, not the order on screen: the latest state whose scene has
    been reached. (None, None) while the lock is still as its picture shows it.
    """
    now = lf["order"].get(scene_id)
    if now is None:
        return (None, None)
    best: tuple[float, str, str] | None = None
    for state in lock.get("states") or []:
        began = lf["order"].get(state.get("from_scene"))
        text = state.get("state")
        if began is None or not text or began > now:
            continue
        if best is None or began >= best[0]:
            best = (began, text, state["from_scene"])
    return (best[1], best[2]) if best else (None, None)


def flat(text: str) -> str:
    """Lower case with every run of whitespace as one space, so a wrapped sentence still matches."""
    return " ".join(text.lower().split())


def check_refs(label: str, sid: str, refs: list[str], lf: dict, out_dir: Path | None
               ) -> tuple[set[str], set[str], list[str], list[str]]:
    """Return (locks whose picture is passed, shots whose frame is passed, errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    ref_locks: set[str] = set()
    ref_frames: set[str] = set()
    # a lock may name its picture with `image` instead of keeping it at locks/<id>.<ext>
    by_image = {lk["image"]: lid for lid, lk in lf["locks"].items() if isinstance(lk.get("image"), str)}
    for ref in refs:
        lock_m, frame_m = REF_LOCK.match(ref), REF_FRAME.match(ref)
        lock_id = frame_id = None
        if ref in by_image:
            lock_id = by_image[ref]
        elif lock_m:
            if lock_m.group(1) not in lf["locks"]:
                errors.append(f"{label}: {sid} passes {ref}, and {lock_m.group(1)} is not a lock in shots.json")
                continue
            lock_id = lock_m.group(1)
        elif frame_m:
            if frame_m.group(1) not in lf["shots"]:
                errors.append(f"{label}: {sid} passes {ref}, and {frame_m.group(1)} is not a shot in shots.json")
                continue
            frame_id = frame_m.group(1)
        else:
            warnings.append(
                f"{label}: {sid} passes {ref}, which is neither a lock picture (locks/<lock id>.<ext>, "
                f"or the path the lock's `image` names) nor a frame of this run "
                f"(frames/round-N/<shot id>.<ext>)"
            )
            continue
        if out_dir is not None and not (out_dir / ref).is_file():
            warnings.append(f"{label}: {sid} passes {ref}, which is not on disk yet")
            # A master's frame may be made later in the same pass. A shot's own frame
            # that does not exist is no picture at all, so it stands in for nothing.
            if frame_id == sid:
                continue
        if lock_id:
            ref_locks.add(lock_id)
        if frame_id:
            ref_frames.add(frame_id)
    return (ref_locks, ref_frames, errors, warnings)


def takes_two_ends(shot: dict) -> bool:
    """Whether the shot is a bridge: a clip that starts on one shot and ends on another."""
    source = shot.get("source") if isinstance(shot.get("source"), dict) else {}
    return bool(source.get("type") == "generate" and source.get("start") and source.get("end"))


def check_long_block(label: str, block: dict, shot: dict, lf: dict, motion: bool,
                     out_dir: Path | None, takes_refs: bool | None = None
                     ) -> tuple[list[str], list[str]]:
    """The long-form rules for one shot's prompt. The shot belongs to a scene in lf."""
    sid, body = block["shot_id"], block["body"]
    low = flat(body)
    scene_id = shot["scene"]
    scene = lf["scenes"][scene_id]
    ref_locks, ref_frames, errors, warnings = check_refs(label, sid, block["refs"], lf, out_dir)

    named = [lf["locks"][lid] for lid in shot.get("locks") or [] if lid in lf["locks"]]
    looks = [lk for lk in lf["locks"].values() if lk.get("kind") == "look" and lk.get("sentence")]
    # frames passed with the prompt that were made in this same scene
    scene_frames = {fid for fid in ref_frames if lf["shots"][fid].get("scene") == scene_id}

    if block["refs"] and takes_refs is False:
        warnings.append(
            f"{label}: {sid} lists pictures under '# refs:', and this generator takes no "
            f"reference pictures. The prompt has to carry every sentence itself"
        )
        ref_locks, ref_frames = set(), set()
        scene_frames = set()

    if motion:
        if not ref_frames:
            message = (
                f"{label}: {sid} is a clip and lists no still under '# refs:'. A clip starts "
                f"from an approved still"
            )
            if any(lk.get("kind") == "character" for lk in named):
                errors.append(message + ". A video generator may take no reference pictures, "
                              "so a face holds only through its first frame")
            else:
                warnings.append(message)
        elif not scene_frames:
            warnings.append(
                f"{label}: {sid} is a clip and starts from a still of another scene. Its first "
                f"frame is a still of {scene_id}, as a rule the shot's own"
            )
        if ref_locks or len(block["refs"]) > 2 or (len(block["refs"]) == 2 and not takes_two_ends(shot)):
            warnings.append(
                f"{label}: {sid} is a clip and lists more than the frame it starts from under "
                f"'# refs:'. sk generate sends a clip with that one frame, so it holds this shot "
                f"back until the other pictures are off the line"
            )
        elif ref_frames and sid not in ref_frames and not takes_two_ends(shot):
            warnings.append(
                f"{label}: {sid} is a clip and names another shot's frame. sk generate starts a clip "
                f"from the shot's own newest frame, and holds back one that names another"
            )
        for lk in named + looks:
            sentence = lk.get("sentence")
            if sentence and flat(sentence) in low:
                warnings.append(
                    f"{label}: {sid} is a clip and describes {lk['id']} again. Its first frame "
                    f"already shows it; describing it again invites the generator to redraw it. "
                    f"Say what moves"
                )
        speech = shot.get("speech") or {}
        line = speech.get("line")
        if speech.get("on_camera") and line and flat(line) not in low:
            warnings.append(
                f"{label}: {sid} has a line spoken on camera, and the prompt does not carry it "
                f"word for word. The mouth cannot match a line the generator never saw"
            )
        return (errors, warnings)

    for lk in named:
        lid, sentence = lk["id"], lk.get("sentence")
        # a frame of this scene that already shows the lock carries it, state and all
        shown = any(lid in (lf["shots"][fid].get("locks") or []) for fid in scene_frames)
        if sentence and not (flat(sentence) in low or lid in ref_locks or shown):
            errors.append(
                f"{label}: {sid} shows {lid}, and the prompt neither carries its sentence word "
                f"for word nor lists its picture under '# refs:'. That is how a second "
                f"{lk.get('name') or lid} appears"
            )
        state, since = lock_state(lk, scene_id, lf)
        if state and flat(state) not in low and not shown:
            errors.append(
                f"{label}: {sid} shows {lid} in the state it has from {since}: \"{state}\". "
                f"The lock picture shows it before the change, so the prompt has to say the "
                f"state word for word"
            )

    if not (ref_locks or ref_frames):
        for lk in looks:
            if flat(lk["sentence"]) not in low:
                errors.append(
                    f"{label}: {sid} passes no picture and does not carry the look "
                    f"({lk['id']}) word for word. Nothing ties this frame to the others"
                )

    light = scene.get("light")
    if light and flat(light) not in low and not scene_frames:
        errors.append(
            f"{label}: {sid} does not carry the light of {scene_id} word for word and starts "
            f"from no frame of that scene. A place lock shows the place at one hour only"
        )

    master = shot.get("derives_from")
    if master and master not in ref_frames:
        warnings.append(
            f"{label}: {sid} is coverage of {master} and does not start from its frame. "
            f"The room and the light will be drawn again"
        )
    return (errors, warnings)


def check_lock_file(path: Path, shots_data: dict, caps: dict[str, dict]
                    ) -> tuple[list[str], list[str]]:
    """prompts/locks/<generator>.txt: the prompts the lock pictures are made from."""
    errors: list[str] = []
    warnings: list[str] = []
    label = f"locks/{path.name}"
    header, blocks = parse_blocks_detailed(path.read_text(encoding="utf-8"), lock_blocks=True)
    if not blocks:
        return ([f"{label}: no lock blocks found; expected '# lock_<name>, ...' lines"], warnings)
    lf = long_form(shots_data)
    if lf is None:
        return ([f"{label}: shots.json has no scenes and no locks, so there is no lock to make"], warnings)

    for field in ("Storyboard", "Generator", "Brand-lock", "Run"):
        if field not in header:
            warnings.append(f"{label}: header is missing '# {field}:'")
    generator = header.get("Generator", "").split()[0] if header.get("Generator") else None
    entry = caps.get(generator) if generator else None
    if generator and entry is None:
        errors.append(
            f"{label}: header names generator '{generator}', which is not an id in "
            f"_capabilities.json"
        )

    out_dir = path.parent.parent.parent
    looks = [lk for lk in lf["locks"].values() if lk.get("kind") == "look" and lk.get("sentence")]
    seen: set[str] = set()
    for block in blocks:
        lid, body = block["shot_id"], block["body"]
        if lid in seen:
            errors.append(f"{label}: {lid} appears in more than one block")
        seen.add(lid)
        lock = lf["locks"].get(lid)
        if lock is None:
            errors.append(f"{label}: names {lid}, which is not a lock in shots.json")
            continue
        if not body:
            errors.append(f"{label}: {lid} has a header but no prompt body")
            continue
        if entry and len(body.split()) > entry["max_prompt_words"]:
            errors.append(
                f"{label}: {lid} is {len(body.split())} words, over the "
                f"{entry['id']} ceiling of {entry['max_prompt_words']}"
            )
        low = flat(body)
        _, _, ref_errors, ref_warnings = check_refs(label, lid, block["refs"], lf, out_dir)
        errors += ref_errors
        warnings += ref_warnings
        sentence = lock.get("sentence")
        if sentence and flat(sentence) not in low:
            errors.append(
                f"{label}: {lid} does not carry its own lock sentence word for word. The "
                f"picture and the sentence have to describe the same thing"
            )
        if lock.get("kind") != "look" and not block["refs"]:
            for lk in looks:
                if flat(lk["sentence"]) not in low:
                    errors.append(
                        f"{label}: {lid} passes no picture and does not carry the look "
                        f"({lk['id']}) word for word. A lock picture made in plain light "
                        f"gives flat light in every shot made from it"
                    )
    return (errors, warnings)


def check_file(
    path: Path, shots_data: dict, caps: dict[str, dict]
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    label = path.name

    text = path.read_text(encoding="utf-8")
    header, detailed = parse_blocks_detailed(text)
    blocks = [(b["shot_id"], b["body"]) for b in detailed]

    if not blocks:
        return ([f"{label}: no shot blocks found; expected '# shot_NN, ...' lines"], warnings)

    for field in HEADER_FIELDS:
        if field not in header:
            warnings.append(f"{label}: header is missing '# {field}:'")

    generator = header.get("Generator", "").split()[0] if header.get("Generator") else None
    entry = caps.get(generator) if generator else None
    if generator and entry is None:
        errors.append(
            f"{label}: header names generator '{generator}', which is not an id in "
            f"_capabilities.json"
        )
    if generator is None:
        # Fall back to the filename: flux.txt or revised-flux.txt
        stem = path.stem.replace("revised-", "")
        entry = caps.get(stem)
        if entry:
            warnings.append(
                f"{label}: no '# Generator:' header, inferred '{stem}' from the filename"
            )

    project = shots_data.get("project", {})
    if "Aspect" in header and header["Aspect"] != project.get("aspect"):
        errors.append(
            f"{label}: header aspect '{header['Aspect']}' does not match "
            f"project.aspect '{project.get('aspect')}'"
        )

    # a shot on the user's own media, a designed frame or a missing picture to shoot has no prompt to write
    shot_ids = [s["id"] for s in shots_data.get("shots", [])
                if (s.get("source") or {}).get("type") not in ("own", "design", "missing")]
    by_id = {s["id"]: s for s in shots_data.get("shots", [])}
    series = shots_data.get("series_lock", {})
    lf = long_form(shots_data)
    out_dir = path.parent.parent.parent
    motion = bool(entry and entry.get("supports_motion"))

    # A long piece is made scene by scene. '# Scenes: scene_02' says which scenes this
    # file covers, and the full-pass check then asks for those scenes only.
    scoped: list[str] | None = None
    if "Scenes" in header:
        scoped = [part.strip() for part in header["Scenes"].split(",") if part.strip()]
        for scene_id in scoped:
            if lf is None or scene_id not in lf["scenes"]:
                errors.append(f"{label}: header names {scene_id}, which is not a scene in shots.json")
        shot_ids = [sid for sid in shot_ids if by_id[sid].get("scene") in scoped]

    seen: set[str] = set()
    covered: set[str] = set()
    previous: dict | None = None
    for block in detailed:
        sid, body = block["shot_id"], block["body"]
        if sid in seen:
            message = f"{label}: {sid} appears in more than one block"
            if previous is not None and previous["shot_id"] == sid and not previous["body"]:
                message += (
                    f". The first '# {sid}' line has no prompt under it, so the second "
                    f"reads as a new block. Write parameters as '# params: ...' on the "
                    f"line under the block header, not as a second '# {sid}, ...' line"
                )
            errors.append(message)
        seen.add(sid)
        previous = block
        for extra in block["covers"]:
            if extra not in by_id:
                errors.append(f"{label}: {sid} covers {extra}, which is not in shots.json")
            covered.add(extra)
        if sid not in by_id:
            errors.append(f"{label}: names {sid}, which is not in shots.json")
            continue
        if not body:
            errors.append(f"{label}: {sid} has a header but no prompt body")
            continue

        if entry:
            words = len(body.split())
            ceiling = entry["max_prompt_words"]
            if words > ceiling:
                errors.append(
                    f"{label}: {sid} is {words} words, over the "
                    f"{entry['id']} ceiling of {ceiling}"
                )

        if lf is not None and by_id[sid].get("scene") in lf["scenes"]:
            # held by its scene and its locks, not by the series_lock
            # a video generator takes its still as a first frame, not as a reference
            takes_refs = None if motion or not entry else bool(entry.get("supports_character_ref"))
            e, w = check_long_block(label, block, by_id[sid], lf, motion, out_dir, takes_refs)
            errors += e
            warnings += w
            continue

        low = flat(body)
        for key in UNIVERSAL_ANCHORS:
            value, source = expected_anchor(by_id[sid], series, key)
            if value and flat(value) not in low:
                errors.append(
                    f"{label}: {sid} does not carry the {source} verbatim. "
                    f"Paraphrasing an anchor is what makes shots stop matching each other"
                )
        character = series.get("character")
        if character and flat(character) not in low:
            warnings.append(
                f"{label}: {sid} does not carry the series_lock character verbatim; "
                f"correct only if this shot has no person in it"
            )

    # Rule 1: text is composited, never described.
    overlays_path = path.parent.parent.parent / "text-overlays.json"
    overlays_data, ov_err = load_json(overlays_path)
    if not ov_err and isinstance(overlays_data, dict):
        for overlay in overlays_data.get("overlays", []):
            content = overlay.get("content")
            if not isinstance(content, str) or len(content) < 8:
                continue
            needle = content.lower().rstrip(".!?")
            for sid, body in blocks:
                # A clip has to carry a line spoken on camera, and a subtitle may repeat it.
                speech = (by_id.get(sid) or {}).get("speech") or {}
                spoken = speech.get("line") if motion and speech.get("on_camera") else None
                if spoken and needle in flat(spoken):
                    continue
                if needle in body.lower():
                    errors.append(
                        f"{label}: {sid} contains the copy of overlay "
                        f"{overlay.get('id')} verbatim. On-screen text is composited, "
                        f"never put in an image prompt"
                    )

    is_revision = path.name.startswith("revised-")
    if not is_revision:
        for missing in [s for s in shot_ids if s not in seen and s not in covered]:
            errors.append(f"{label}: full pass is missing a block for {missing}")

    return (errors, warnings)


def collect_prompt_files(target: Path) -> tuple[Path | None, list[Path]]:
    """Return (output_dir, prompt files). Accepts an output dir or a single file."""
    if target.is_file():
        # prompts/round-N/<file>.txt  ->  output dir is three levels up
        return (target.parent.parent.parent, [target])
    if target.is_dir():
        found = sorted(target.glob("prompts/round-*/*.txt"))
        if not found:
            found = sorted(target.glob("prompts/*.txt"))  # pre-3.0.0 flat layout
        found += sorted(target.glob("prompts/locks/*.txt"))
        return (target, found)
    return (None, [])


def validate_target(target: Path) -> tuple[list[str], list[str]]:
    out_dir, files = collect_prompt_files(target)
    if out_dir is None:
        return ([f"not a file or directory: {target}"], [])
    if not files:
        return ([f"no prompt files found under {target}"], [])

    shots_data, err = load_json(out_dir / "shots.json")
    if err:
        return ([f"cannot read shots.json next to the prompts: {err}"], [])

    caps = capability_map()
    errors: list[str] = []
    warnings: list[str] = []
    for path in files:
        check = check_lock_file if path.parent.name == "locks" else check_file
        e, w = check(path, shots_data, caps)
        errors += e
        warnings += w
    return (errors, warnings)


SHOTS_FIXTURE = {
    "project": {"aspect": "9:16"},
    "series_lock": {
        "character": "founder in a navy crewneck",
        "environment": "minimalist home office, oak desk",
        "lighting": "soft window light from camera-left",
        "color_grade": "warm filmic with muted teal shadows",
    },
    "shots": [{"id": "shot_01"}, {"id": "shot_02"}],
}


def _fixture(body_01: str, body_02: str | None = None, aspect: str = "9:16") -> str:
    out = [
        "# Storyboard: Fixture",
        "# Generator: flux",
        f"# Aspect: {aspect}",
        "# Brand-lock: brand-lock.snapshot.md",
        "# Run: 20260730T180000Z-7c41e0a9",
        "# Round: 1",
        "",
        "# shot_01, hook, 0.0-2.0s, MCU eye-level static",
        body_01,
        "",
    ]
    if body_02 is not None:
        out += ["# shot_02, pain, 2.0-6.0s, MS eye-level push", body_02, ""]
    return "\n".join(out)


def selftest() -> int:
    import tempfile

    ok = True
    sl = SHOTS_FIXTURE["series_lock"]
    good = (
        f"Medium close-up of a {sl['character']}. {sl['environment']}. "
        f"{sl['lighting']}. {sl['color_grade']}. Photorealistic."
    )
    drifted = (
        "Medium close-up of a founder in a navy sweater. A minimal home office with "
        "an oak desk. Soft light from the left. Warm grade with teal shadows."
    )

    cases = [
        ("a compliant full pass passes", _fixture(good, good), False),
        ("a paraphrased anchor is caught", _fixture(drifted, good), True),
        ("a missing shot in a full pass is caught", _fixture(good), True),
        ("an aspect mismatch is caught", _fixture(good, good, aspect="16:9"), True),
        (
            "an over-ceiling prompt is caught",
            _fixture(good + " extra" * 200, good),
            True,
        ),
        (
            "an unknown shot id is caught",
            _fixture(good, good).replace("# shot_02,", "# shot_09,"),
            True,
        ),
        (
            "a duplicate shot block is caught",
            _fixture(good, good).replace("# shot_02,", "# shot_01,"),
            True,
        ),
        (
            "an empty prompt body is caught",
            _fixture(good, ""),
            True,
        ),
    ]

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "output"
        (out / "prompts" / "round-1").mkdir(parents=True)
        (out / "shots.json").write_text(json.dumps(SHOTS_FIXTURE))
        caps = capability_map()
        for label, text, should_fail in cases:
            p = out / "prompts" / "round-1" / "flux.txt"
            p.write_text(text)
            errors, _ = check_file(p, SHOTS_FIXTURE, caps)
            if bool(errors) == should_fail:
                print(f"  ok    selftest: {label}")
            else:
                print(f"  FAIL  selftest: {label} -> {errors or '(no errors)'}")
                ok = False

        # A shot on the user's own media needs no prompt, so a pass may leave it out.
        own_fixture = {**SHOTS_FIXTURE, "shots": [{"id": "shot_01"}, {"id": "shot_02", "source": {"type": "own", "media": "m01"}}]}
        p = out / "prompts" / "round-1" / "flux.txt"
        p.write_text(_fixture(good))
        errors, _ = check_file(p, own_fixture, caps)
        if not any("missing a block" in e for e in errors):
            print("  ok    selftest: a shot on your own media needs no block")
        else:
            print(f"  FAIL  selftest: own-media shot reported missing -> {errors}")
            ok = False

        # Rule 1: overlay copy leaking into a prompt.
        (out / "text-overlays.json").write_text(
            json.dumps(
                {
                    "version": "1.0",
                    "overlays": [
                        {"id": "text_01", "content": "You are the bottleneck."}
                    ],
                }
            )
        )
        p = out / "prompts" / "round-1" / "flux.txt"
        p.write_text(_fixture(good + " The words You are the bottleneck appear.", good))
        errors, _ = check_file(p, SHOTS_FIXTURE, caps)
        if any("composited" in e for e in errors):
            print("  ok    selftest: overlay copy inside a prompt is caught")
        else:
            print(f"  FAIL  selftest: overlay leak not caught -> {errors}")
            ok = False

        # A revision file covers a subset, and that is not an error.
        rev = out / "prompts" / "round-2"
        rev.mkdir()
        rp = rev / "revised-flux.txt"
        rp.write_text(_fixture(good))
        errors, _ = check_file(rp, SHOTS_FIXTURE, caps)
        if not errors:
            print("  ok    selftest: a revision file may cover a subset of shots")
        else:
            print(f"  FAIL  selftest: revision subset flagged -> {errors}")
            ok = False

        # Parameters on their own '# params:' line are an annotation, not a block.
        p.write_text(
            _fixture(good, good).replace(
                "# shot_01, hook, 0.0-2.0s, MCU eye-level static\n",
                "# shot_01, hook, 0.0-2.0s, MCU eye-level static\n"
                "# params: ar=9:16, seed=2840193\n",
            )
        )
        errors, _ = check_file(p, SHOTS_FIXTURE, caps)
        if not errors:
            print("  ok    selftest: a '# params:' line under the header is accepted")
        else:
            print(f"  FAIL  selftest: '# params:' line flagged -> {errors}")
            ok = False

        # The old form, a second '# shot_01, params:' line, is caught with a hint.
        p.write_text(
            _fixture(good, good).replace(
                "# shot_01, hook, 0.0-2.0s, MCU eye-level static\n",
                "# shot_01, hook, 0.0-2.0s, MCU eye-level static\n"
                "# shot_01, params: ar=9:16, seed=2840193\n",
            )
        )
        errors, _ = check_file(p, SHOTS_FIXTURE, caps)
        if any("Write parameters as '# params: ...'" in e for e in errors):
            print("  ok    selftest: a params line written as a second shot header is caught")
        else:
            print(f"  FAIL  selftest: old params form not explained -> {errors}")
            ok = False

        # A multi-shot sequence block names the other shots it renders.
        p.write_text(
            _fixture(good).replace(
                "# shot_01, hook, 0.0-2.0s, MCU eye-level static\n",
                "# shot_01, hook, 0.0-6.0s, multi-shot sequence\n# covers: shot_02\n",
            )
        )
        errors, _ = check_file(p, SHOTS_FIXTURE, caps)
        if not errors:
            print("  ok    selftest: '# covers:' counts the other shots of a sequence")
        else:
            print(f"  FAIL  selftest: covered shot reported missing -> {errors}")
            ok = False

        # An environment override with its own text: the prompt carries the override,
        # not the series anchor.
        override = "rooftop terrace at dusk, city skyline behind"
        shots_override = json.loads(json.dumps(SHOTS_FIXTURE))
        shots_override["shots"][1]["environment_ref"] = override
        with_override = good.replace(sl["environment"], override)
        p.write_text(_fixture(good, with_override))
        errors, _ = check_file(p, shots_override, caps)
        if not errors:
            print("  ok    selftest: an environment override replaces the series anchor")
        else:
            print(f"  FAIL  selftest: override not honoured -> {errors}")
            ok = False

        p.write_text(_fixture(good, good))
        errors, _ = check_file(p, shots_override, caps)
        if any("environment_ref override" in e for e in errors):
            print("  ok    selftest: a prompt missing its override text is caught")
        else:
            print(f"  FAIL  selftest: missing override text not caught -> {errors}")
            ok = False

    ok = _selftest_long(caps) and ok

    print()
    print("Selftest passed." if ok else "Selftest FAILED.")
    return 0 if ok else 1


LONG_FIXTURE = {
    "project": {"aspect": "16:9", "form": "long"},
    "series_lock": {
        "character": "two people on a farm",
        "environment": "a farm",
        "lighting": "one source",
        "color_grade": "natural colour",
    },
    "scenes": [
        {"id": "scene_01", "story_order": 1, "light": "the window on the left, blue and fading"},
        {"id": "scene_02", "story_order": 2, "light": "small fires between the rows, from below"},
    ],
    "locks": [
        {"id": "lock_look", "kind": "look", "sentence": "35mm film, one source of light, true skin tones."},
        {"id": "lock_mara", "kind": "character", "name": "Mara",
         "sentence": "A woman of forty with short dark hair, a navy coat.",
         "states": [{"from_scene": "scene_02", "state": "wears a green wax coat over the navy coat"}]},
        {"id": "lock_kitchen", "kind": "place", "sentence": "A low kitchen with a pine table and a black range."},
    ],
    "shots": [
        {"id": "shot_001", "scene": "scene_01", "setup": "master",
         "locks": ["lock_mara", "lock_kitchen"]},
        {"id": "shot_002", "scene": "scene_01", "setup": "single", "locks": ["lock_mara"],
         "derives_from": "shot_001",
         "speech": {"speaker": "Mara", "line": "It is a fair price.", "on_camera": True}},
        {"id": "shot_003", "scene": "scene_02", "setup": "master", "locks": ["lock_mara"]},
        {"id": "shot_004", "scene": "scene_02", "setup": "insert", "locks": [],
         "source": {"type": "missing", "why": "to film", "fill": "shoot"}},
    ],
}


def _long_file(blocks: list[tuple[str, str]], generator: str = "gpt-image",
               scenes: str | None = None) -> str:
    out = [
        "# Storyboard: Long fixture",
        f"# Generator: {generator}",
        "# Aspect: 16:9",
        "# Brand-lock: brand-lock.snapshot.md",
        "# Run: 20260730T180000Z-7c41e0a9",
        "# Round: 1",
    ]
    if scenes:
        out.append(f"# Scenes: {scenes}")
    out.append("")
    for head, body in blocks:
        out += [f"# {head}", body, ""]
    return "\n".join(out)


def _selftest_long(caps: dict[str, dict]) -> bool:
    """The long-form rules: each one fires on the mistake it names, and not otherwise."""
    import tempfile

    lk = {l["id"]: l["sentence"] for l in LONG_FIXTURE["locks"]}
    light_1 = LONG_FIXTURE["scenes"][0]["light"]
    light_2 = LONG_FIXTURE["scenes"][1]["light"]
    state = LONG_FIXTURE["locks"][1]["states"][0]["state"]

    master = (f"{lk['lock_look']} {lk['lock_mara']} {lk['lock_kitchen']} "
              f"She stands by the door. Light: {light_1}.")
    by_refs = ("shot_001, master\n# refs: locks/lock_kitchen.png, locks/lock_mara.png",
               f"She stands by the door. Light: {light_1}.")
    coverage = ("shot_002, single\n# refs: frames/round-1/shot_001.png",
                "Move the camera to a close view of her face. Keep everything else.")
    night = f"{lk['lock_look']} {lk['lock_mara']} She {state}. Light: {light_2}."

    def full(b1, b2=coverage, b3=("shot_003, master", night)):
        return _long_file([b1, b2, b3])

    # (label, file text, text an error must contain or None for no errors, warning text or None)
    cases = [
        ("long form: sentences word for word pass without the series_lock anchors",
         full(("shot_001, master", master)), None, None),
        ("long form: lock pictures under '# refs:' stand in for the sentences",
         full(by_refs), None, None),
        ("long form: a paraphrased lock sentence with no picture is caught",
         full(("shot_001, master", master.replace("short dark hair", "cropped dark hair"))),
         "shows lock_mara", None),
        ("long form: a missing scene light is caught",
         full(("shot_001, master", master.replace(light_1, "blue window light"))),
         "light of scene_01", None),
        ("long form: a frame with no picture and no look is caught",
         full(("shot_001, master", master.replace(lk["lock_look"], "Film still."))),
         "does not carry the look", None),
        ("long form: a lock in a new state has to say the state",
         full(("shot_001, master", master), coverage,
              ("shot_003, master", night.replace(state, "has a green coat on"))),
         "in the state it has from scene_02", None),
        ("long form: a place lock from another hour does not carry the light",
         full(("shot_001, master", master), coverage,
              ("shot_003, master\n# refs: locks/lock_mara.png", f"She {state}. By the fires.")),
         "light of scene_02", None),
        ("long form: coverage that does not start from its master is warned",
         full(("shot_001, master", master),
              ("shot_002, single\n# refs: locks/lock_mara.png", f"Close on her face. Light: {light_1}.")),
         None, "is coverage of shot_001"),
        ("long form: a reference to a lock that is not in the plan is caught",
         full(("shot_001, master\n# refs: locks/lock_ghost.png", master)),
         "lock_ghost is not a lock", None),
        ("long form: '# Scenes:' limits the full pass to those scenes",
         _long_file([("shot_001, master", master), coverage], scenes="scene_01"), None, None),
        ("long form: a full pass still needs every generated shot",
         _long_file([("shot_001, master", master), coverage]), "missing a block for shot_003", None),
        ("long form: '# Scenes:' naming an unknown scene is caught",
         _long_file([("shot_001, master", master), coverage], scenes="scene_09"),
         "scene_09, which is not a scene", None),
        ("long form: a clip with a person and no first frame is caught",
         _long_file([("shot_002, single", "She turns her head to the window, once.")],
                    generator="kling", scenes="scene_01"),
         "is a clip and lists no still", None),
    ]

    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "prompts" / "round-1"
        folder.mkdir(parents=True)
        for label, text, want_error, want_warning in cases:
            path = folder / "gpt-image.txt"
            path.write_text(text)
            errors, warnings = check_file(path, LONG_FIXTURE, caps)
            if want_error is None:
                good = not errors
            else:
                good = any(want_error in e for e in errors)
            if want_warning is not None:
                good = good and any(want_warning in w for w in warnings)
            print(f"  {'ok  ' if good else 'FAIL'}  selftest: {label}"
                  + ("" if good else f" -> errors {errors} warnings {warnings}"))
            ok = ok and good

        # a clip: starts from a still, says what moves, carries the spoken line
        still = Path(tmp) / "frames" / "round-1" / "shot_002.png"
        still.parent.mkdir(parents=True)
        still.write_bytes(b"still")
        clip = folder / "revised-kling.txt"
        clip.write_text(_long_file(
            [("shot_002, single\n# refs: frames/round-1/shot_002.png",
              f"{lk['lock_mara']} She turns her head to the window.")], generator="kling"))
        errors, warnings = check_file(clip, LONG_FIXTURE, caps)
        good = (not errors and any("describes lock_mara again" in w for w in warnings)
                and any("spoken on camera" in w for w in warnings))
        print(f"  {'ok  ' if good else 'FAIL'}  selftest: long form: a clip that describes the "
              f"person again, or drops its line, is warned" + ("" if good else f" -> {errors} {warnings}"))
        ok = ok and good

        clip.write_text(_long_file(
            [("shot_002, single\n# refs: frames/round-1/shot_002.png",
              'She turns her head to the window and says "It is a fair price."')], generator="kling"))
        errors, warnings = check_file(clip, LONG_FIXTURE, caps)
        good = not errors and not [w for w in warnings if "on disk" not in w]
        print(f"  {'ok  ' if good else 'FAIL'}  selftest: long form: a clip from a still that says "
              f"what moves passes" + ("" if good else f" -> {errors} {warnings}"))
        ok = ok and good

        # A '# refs:' line is not a way round the rules.
        dodge = folder / "gpt-image.txt"
        dodge.write_text(_long_file(
            [("shot_003, master\n# refs: frames/round-1/shot_003.png", "A woman in a room.")]))
        errors, _ = check_file(dodge, LONG_FIXTURE, caps)
        good = any("neither carries its sentence" in e for e in errors)
        print(f"  {'ok  ' if good else 'FAIL'}  selftest: long form: a shot's own frame that does "
              f"not exist stands in for nothing" + ("" if good else f" -> {errors}"))
        ok = ok and good

        dodge.write_text(_long_file(
            [("shot_004, insert\n# refs: moodboard.png", "A cup on a table.")]))
        errors, _ = check_file(dodge, LONG_FIXTURE, caps)
        good = any("does not carry the look" in e for e in errors)
        print(f"  {'ok  ' if good else 'FAIL'}  selftest: long form: a picture that is no lock and "
              f"no frame does not carry the look" + ("" if good else f" -> {errors}"))
        ok = ok and good

        import textwrap
        wrapped = textwrap.fill(f"{lk['lock_look']} {lk['lock_mara']} She stands by the door.", 40)
        dodge.write_text(_long_file([("shot_003, master", wrapped)]))
        errors, _ = check_file(dodge, LONG_FIXTURE, caps)
        good = not any("neither carries its sentence" in e or "does not carry the look" in e for e in errors)
        print(f"  {'ok  ' if good else 'FAIL'}  selftest: long form: a sentence wrapped across lines "
              f"is still word for word" + ("" if good else f" -> {errors}"))
        ok = ok and good

        no_refs = folder / "ideogram.txt"
        no_refs.write_text(_long_file(
            [("shot_003, master\n# refs: locks/lock_mara.png", "A woman by a door.")], generator="ideogram"))
        errors, warnings = check_file(no_refs, LONG_FIXTURE, caps)
        good = (any("takes no reference pictures" in w for w in warnings)
                and any("neither carries its sentence" in e for e in errors))
        print(f"  {'ok  ' if good else 'FAIL'}  selftest: long form: pictures listed for a generator "
              f"that takes none stand in for nothing" + ("" if good else f" -> {errors} {warnings}"))
        ok = ok and good
        no_refs.unlink()

        named = json.loads(json.dumps(LONG_FIXTURE))
        for lock in named["locks"]:
            if lock["id"] == "lock_mara":
                lock["image"] = "refs/mara.png"
        dodge.write_text(_long_file(
            [("shot_003, master\n# refs: refs/mara.png", f"{lk['lock_look']} She stands by the door.")]))
        errors, _ = check_file(dodge, named, caps)
        good = not any("neither carries its sentence" in e for e in errors)
        print(f"  {'ok  ' if good else 'FAIL'}  selftest: long form: a lock picture at the path its "
              f"`image` names is that lock's picture" + ("" if good else f" -> {errors}"))
        ok = ok and good
        dodge.unlink()

        # lock pictures
        locks_dir = Path(tmp) / "prompts" / "locks"
        locks_dir.mkdir()
        lock_file = locks_dir / "gpt-image.txt"
        head = ("# Storyboard: Long fixture\n# Generator: gpt-image\n"
                "# Brand-lock: brand-lock.snapshot.md\n# Run: 20260730T180000Z-7c41e0a9\n\n")
        lock_cases = [
            ("lock pictures: its own sentence and the look pass",
             f"# lock_mara, two views\n{lk['lock_look']} {lk['lock_mara']} Two views, waist up.\n", None),
            ("lock pictures: a lock made as an edit of another lock needs no look paragraph",
             f"# lock_mara, in the kitchen\n# refs: locks/lock_kitchen.png\n{lk['lock_mara']} Standing by the range.\n", None),
            ("lock pictures: a paraphrased sentence is caught",
             f"# lock_mara\n{lk['lock_look']} A woman around forty, dark hair, navy coat.\n",
             "its own lock sentence"),
            ("lock pictures: a lock made in plain light is caught",
             f"# lock_mara\n{lk['lock_mara']} Plain grey studio background.\n", "does not carry the look"),
            ("lock pictures: a lock that is not in the plan is caught",
             f"# lock_ghost\n{lk['lock_look']} Someone.\n", "not a lock in shots.json"),
        ]
        for label, body, want_error in lock_cases:
            lock_file.write_text(head + body)
            errors, _ = check_lock_file(lock_file, LONG_FIXTURE, caps)
            good = (not errors) if want_error is None else any(want_error in e for e in errors)
            print(f"  {'ok  ' if good else 'FAIL'}  selftest: {label}" + ("" if good else f" -> {errors}"))
            ok = ok and good
    return ok


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("Usage: python tools/validate_prompts.py <output-dir|prompt-file> [...]")
        print("       python tools/validate_prompts.py --examples")
        print("       python tools/validate_prompts.py --selftest")
        return 2
    if "--selftest" in args:
        return selftest()

    targets = [WORKED_RUN] if "--examples" in args else [Path(a) for a in args]

    print(f"Validating prompt files for {len(targets)} target(s)")
    print()

    total_errors = 0
    total_warnings = 0
    for target in targets:
        errors, warnings = validate_target(target)
        try:
            shown = target.relative_to(REPO_ROOT)
        except ValueError:
            shown = target
        total_warnings += len(warnings)
        if not errors:
            print(f"  ok    {shown}")
        else:
            total_errors += len(errors)
            print(f"  FAIL  {shown}")
            for e in errors:
                print(f"        - {e}")
        for w in warnings:
            print(f"  warn  {shown}: {w}")

    print()
    if total_errors == 0:
        print(f"All prompt files valid ({total_warnings} warning(s)).")
        return 0
    print(f"FAILED: {total_errors} error(s) across prompt files.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
