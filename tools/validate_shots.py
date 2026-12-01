#!/usr/bin/env python3
"""
Validate a storyboard output set: shots.json and text-overlays.json, as instances.

Schema validation alone was never enough here. Every rule below is documented in
skills/storyboard-architect/SKILL.md as a quality-bar checkbox, which means it was
enforced by a model remembering to check it. These are the same rules, executable.

Checks:
  1. shots.json validates against shots.schema.json.
  2. text-overlays.json validates against text-overlays.schema.json.
  3. Timing: end > start, no duplicate ids, no gaps, no overlaps, and the covered
     span matches project.duration_s within TIMING_TOLERANCE_S.
  4. Reference integrity, both directions: every shot.on_screen_text resolves to an
     overlay, every overlay.shot_id resolves to a shot, and every overlay is
     reachable from at least one shot.
  5. Overlay timing sits inside its shot window and exit is after enter.
  6. Every overlay color appears in the brand-lock palette.
  7. brand_lock_ref resolves on disk.
  8. Every assets.generated[].generator is a real id in the capability matrix.
  9. Long form (version 1.3): every shot's scene and locks exist, coverage derives
     from a master in its own scene, lenses stay inside the piece's set, a line on
     camera fits its shot. Scenes with no master and unpaired over-shoulders warn.
 10. Warnings for prose leaks: on-screen copy repeated in a shot subject, raw hex in
     a shot subject, shot ids out of chronological order, overlay fonts not named in
     the brand-lock typography section.

Usage:
    python tools/validate_shots.py <output-dir> [...]
    python tools/validate_shots.py path/to/shots.json [...]
    python tools/validate_shots.py --examples          # every bundled example
    python tools/validate_shots.py --selftest          # prove the checks fire
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ImportError:
    print("ERROR: jsonschema not installed. Run: pip install pyyaml jsonschema")
    sys.exit(1)

from _shotkit import (
    HEX_RE,
    REPO_ROOT,
    as_overlay_ids,
    as_shot_ids,
    capability_ids,
    folder_ref,
    load_json,
    palette_hexes,
    parse_typography,
)

SHOTS_SCHEMA = (
    REPO_ROOT / "skills" / "storyboard-architect" / "templates" / "shots.schema.json"
)
OVERLAYS_SCHEMA = (
    REPO_ROOT
    / "skills"
    / "storyboard-architect"
    / "templates"
    / "text-overlays.schema.json"
)
EXAMPLES_DIR = REPO_ROOT / "skills" / "storyboard-architect" / "examples"
LONG_FORM_EXAMPLES_DIR = REPO_ROOT / "skills" / "long-form-architect" / "examples"

TIMING_TOLERANCE_S = 0.1


def _schema_errors(data, validator: Draft202012Validator, label: str) -> list[str]:
    out = []
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        loc = "/".join(str(p) for p in err.path) or "(root)"
        out.append(f"{label} schema: {loc}: {err.message}")
    return out


def check_timing(shots: list[dict], duration_s: float) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    seen: set[str] = set()
    for shot in shots:
        sid = shot.get("id", "?")
        if sid in seen:
            errors.append(f"timing: duplicate shot id '{sid}'")
        seen.add(sid)
        start, end = shot.get("start"), shot.get("end")
        if isinstance(start, (int, float)) and isinstance(end, (int, float)):
            # an optional shot (a missing picture, a suggested bridge) sits at one point in time until it is filled
            if shot.get("optional") is True and end == start:
                continue
            if end <= start:
                errors.append(
                    f"timing: {sid} has end ({end}) not after start ({start})"
                )

    timed = [
        s
        for s in shots
        if isinstance(s.get("start"), (int, float))
        and isinstance(s.get("end"), (int, float))
        and not (s.get("optional") is True and s["end"] == s["start"])
    ]
    if not timed:
        return errors, warnings

    ordered = sorted(timed, key=lambda s: (s["start"], s["end"]))
    for a, b in zip(ordered, ordered[1:]):
        if b["start"] > a["end"] + 1e-9:
            errors.append(
                f"timing: gap between {a['id']} (ends {a['end']}) and "
                f"{b['id']} (starts {b['start']})"
            )
        elif b["start"] < a["end"] - 1e-9:
            errors.append(
                f"timing: overlap between {a['id']} (ends {a['end']}) and "
                f"{b['id']} (starts {b['start']})"
            )

    span = max(s["end"] for s in timed) - min(s["start"] for s in timed)
    if abs(span - duration_s) > TIMING_TOLERANCE_S:
        errors.append(
            f"timing: covered span {span:g}s does not match project.duration_s "
            f"{duration_s:g}s (tolerance {TIMING_TOLERANCE_S}s)"
        )

    if [s["id"] for s in timed] != [s["id"] for s in ordered]:
        warnings.append(
            "timing: shot ids are not in chronological order; readers assume they are"
        )

    return errors, warnings


def check_version_features(shots: list[dict], version: str) -> list[str]:
    """Features may not be used below the version that introduced them."""
    errors: list[str] = []
    if version in ("1.0", "1.1"):
        for shot in shots:
            if isinstance(shot.get("on_screen_text"), list):
                errors.append(
                    f"version: {shot.get('id')} uses the array form of on_screen_text, "
                    f"which requires version 1.2 (file declares {version})"
                )
    if version == "1.0":
        for shot in shots:
            if shot.get("assets") is not None:
                errors.append(
                    f"version: {shot.get('id')} carries an assets block, which "
                    f"requires version 1.1 or later (file declares 1.0)"
                )
    return errors


LONG_FORM_SHOT_FIELDS = ("scene", "setup", "lens_mm", "locks", "derives_from", "speech")
LONG_FORM_PROJECT_FIELDS = ("form", "kind", "lenses_mm")
MAX_LENSES = 4
# People speak at about 150 words a minute. A line longer than this cannot fit its shot.
WORDS_PER_SECOND = 2.5


def check_long_form(data: dict) -> tuple[list[str], list[str]]:
    """The long-form fields of version 1.3: scenes, locks, coverage, lenses and speech.

    A plan with none of these fields passes untouched, so a 1.2 file behaves as before.
    """
    errors: list[str] = []
    warnings: list[str] = []
    version = data.get("version", "")
    project = data.get("project") or {}
    shots = data.get("shots") or []
    scenes = data.get("scenes") or []
    locks = data.get("locks") or []

    used = [f"project.{k}" for k in LONG_FORM_PROJECT_FIELDS if k in project]
    used += [k for k in ("scenes", "locks") if k in data]
    for shot in shots:
        used += [f"{shot.get('id')}.{k}" for k in LONG_FORM_SHOT_FIELDS if k in shot]
    if not used:
        return errors, warnings
    if version != "1.3":
        errors.append(
            f"version: {used[0]} is a long-form field, which requires version 1.3 "
            f"(file declares {version})"
        )
        return errors, warnings

    scene_ids: dict[str, dict] = {}
    for scene in scenes:
        sid = scene.get("id")
        if sid in scene_ids:
            errors.append(f"long form: duplicate scene id '{sid}'")
        scene_ids[sid] = scene
    lock_ids: dict[str, dict] = {}
    for lock in locks:
        lid = lock.get("id")
        if lid in lock_ids:
            errors.append(f"long form: duplicate lock id '{lid}'")
        lock_ids[lid] = lock

    for lock in locks:
        for state in lock.get("states") or []:
            if state.get("from_scene") not in scene_ids:
                errors.append(
                    f"long form: lock {lock.get('id')} changes state from "
                    f"'{state.get('from_scene')}', which is not a scene"
                )
    ordered = [sc for sc in scenes if isinstance(sc.get("story_order"), (int, float))]
    if ordered and len(ordered) != len(scenes):
        warnings.append(
            f"long form: {len(ordered)} of {len(scenes)} scenes have a story_order. It counts "
            f"only when every scene has one, so the scenes are read in list order"
        )
    for scene in scenes:
        place = scene.get("place")
        if place is not None:
            if place not in lock_ids:
                errors.append(f"long form: {scene.get('id')} is set in '{place}', which is not a lock")
            elif lock_ids[place].get("kind") not in ("place", "vehicle"):  # a scene can be set on a ship
                warnings.append(f"long form: {scene.get('id')} is set in '{place}', a lock of kind {lock_ids[place].get('kind')}, not place")
        for person in scene.get("who") or []:
            if person.get("lock") not in lock_ids:
                errors.append(f"long form: {scene.get('id')} names '{person.get('lock')}', which is not a lock")

    by_id = {shot.get("id"): shot for shot in shots}
    long_piece = project.get("form") == "long"
    if long_piece and not scenes:
        errors.append("long form: project.form is long but the plan has no scenes")
    in_scene: dict[str, list[dict]] = {sid: [] for sid in scene_ids}
    for shot in shots:
        sid, scene = shot.get("id"), shot.get("scene")
        if scene is None:
            # a title card or any other drawn card belongs to no scene
            is_card = (shot.get("source") or {}).get("type") == "design"
            if long_piece and not shot.get("optional") and not is_card:
                errors.append(f"long form: {sid} names no scene; every shot of a long piece belongs to one")
            elif scenes and not shot.get("optional") and not is_card:
                warnings.append(
                    f"long form: {sid} names no scene in a plan that has scenes, so no lock or "
                    f"continuity check holds it. Set project.form to \"long\" to make this an error"
                )
        elif scene not in scene_ids:
            errors.append(f"long form: {sid} is in '{scene}', which is not a scene")
        else:
            in_scene[scene].append(shot)
        for lock in shot.get("locks") or []:
            if lock not in lock_ids:
                errors.append(f"long form: {sid} shows '{lock}', which is not a lock")
        parent_id = shot.get("derives_from")
        if parent_id is not None:
            parent = by_id.get(parent_id)
            if parent_id == sid:
                errors.append(f"long form: {sid} derives from itself")
            elif parent is None:
                errors.append(f"long form: {sid} derives from '{parent_id}', which is not a shot")
            elif parent.get("scene") != scene:
                errors.append(
                    f"long form: {sid} derives from {parent_id}, which is in another scene; "
                    f"coverage is made from its own scene's master"
                )
            elif parent.get("setup") not in ("master", "establishing"):
                warnings.append(f"long form: {sid} derives from {parent_id}, which is not a master or establishing shot")
        speech = shot.get("speech")
        if isinstance(speech, dict) and speech.get("on_camera"):
            words = len(str(speech.get("line", "")).split())
            length = float(shot.get("end", 0)) - float(shot.get("start", 0))
            if length > 0 and words > WORDS_PER_SECOND * length:
                warnings.append(
                    f"long form: {sid} has a {words}-word line on camera in {length:g}s; "
                    f"it takes about {words / WORDS_PER_SECOND:.0f}s to say"
                )

    for scene_id, members in in_scene.items():
        if not members:
            warnings.append(f"long form: {scene_id} has no shots")
            continue
        setups = [shot.get("setup") for shot in members]
        if len(members) > 2 and not ({"master", "establishing"} & set(setups)):
            warnings.append(
                f"long form: {scene_id} has {len(members)} shots and no master or establishing shot; "
                f"nothing shows where everyone is"
            )
        if setups.count("over-shoulder") % 2:
            warnings.append(f"long form: {scene_id} has an over-shoulder with no partner the other way")

    lens_set = project.get("lenses_mm")
    lenses = sorted({shot["lens_mm"] for shot in shots if "lens_mm" in shot})
    if lens_set:
        for shot in shots:
            if "lens_mm" in shot and shot["lens_mm"] not in lens_set:
                errors.append(
                    f"long form: {shot.get('id')} uses a {shot['lens_mm']:g} mm lens, "
                    f"which is not in project.lenses_mm {lens_set}"
                )
    elif len(lenses) > MAX_LENSES:
        warnings.append(
            f"long form: {len(lenses)} focal lengths in use ({', '.join(f'{x:g}' for x in lenses)}); "
            f"keep a piece to three, {MAX_LENSES} at most"
        )

    return errors, warnings


def check_references(
    shots: list[dict], overlays: list[dict]
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    shot_ids = {s.get("id") for s in shots}
    overlay_ids: set[str] = set()
    for overlay in overlays:
        oid = overlay.get("id")
        if oid in overlay_ids:
            errors.append(f"reference: duplicate overlay id '{oid}'")
        overlay_ids.add(oid)

    referenced: set[str] = set()
    for shot in shots:
        for oid in as_overlay_ids(shot.get("on_screen_text")):
            referenced.add(oid)
            if oid not in overlay_ids:
                errors.append(
                    f"reference: {shot.get('id')}.on_screen_text '{oid}' has no "
                    f"entry in text-overlays.json"
                )

    for overlay in overlays:
        oid = overlay.get("id")
        for sid in as_shot_ids(overlay.get("shot_id")):
            if sid not in shot_ids:
                errors.append(
                    f"reference: overlay {oid}.shot_id '{sid}' has no entry in shots.json"
                )
        if oid not in referenced:
            errors.append(
                f"reference: overlay {oid} is not reachable from any "
                f"shot.on_screen_text, so no renderer will show it"
            )

    return errors, warnings


def check_overlay_windows(shots: list[dict], overlays: list[dict]) -> list[str]:
    errors: list[str] = []
    by_id = {
        s["id"]: s
        for s in shots
        if isinstance(s.get("start"), (int, float))
        and isinstance(s.get("end"), (int, float))
    }

    for overlay in overlays:
        oid = overlay.get("id")
        enter = (overlay.get("enter") or {}).get("at")
        exit_at = (overlay.get("exit") or {}).get("at")
        if not isinstance(enter, (int, float)) or not isinstance(exit_at, (int, float)):
            continue
        if exit_at <= enter:
            errors.append(
                f"overlay: {oid} exit ({exit_at}) is not after enter ({enter})"
            )
        windows = [by_id[s] for s in as_shot_ids(overlay.get("shot_id")) if s in by_id]
        if not windows:
            continue
        lo = min(w["start"] for w in windows)
        hi = max(w["end"] for w in windows)
        if enter < lo - 1e-9 or exit_at > hi + 1e-9:
            errors.append(
                f"overlay: {oid} timing {enter}-{exit_at}s falls outside its shot "
                f"window {lo:g}-{hi:g}s"
            )

    return errors


def check_brand_alignment(
    shots: list[dict], overlays: list[dict], brand_lock_text: str | None
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if brand_lock_text is None:
        warnings.append(
            "brand: brand_lock_ref did not resolve, so palette and font checks were skipped"
        )
        return errors, warnings

    allowed = palette_hexes(brand_lock_text)
    for overlay in overlays:
        color = overlay.get("color")
        if isinstance(color, str) and color.lower() not in allowed:
            errors.append(
                f"brand: overlay {overlay.get('id')} color {color} is not in the "
                f"brand-lock palette"
            )

    for overlay in overlays:
        for key in ("accent", "plate"):
            value = overlay.get(key)
            if isinstance(value, str) and value.lower() not in allowed:
                errors.append(
                    f"brand: overlay {overlay.get('id')} {key} {value} is not in the "
                    f"brand-lock palette"
                )

    fonts = {v.lower() for v in parse_typography(brand_lock_text).values() if v}
    if fonts:
        for overlay in overlays:
            font = overlay.get("font")
            if isinstance(font, str) and font.lower() not in fonts:
                warnings.append(
                    f"brand: overlay {overlay.get('id')} font '{font}' is not a font "
                    f"declared in the brand-lock typography section"
                )

    for shot in shots:
        subject = shot.get("subject")
        if not isinstance(subject, str):
            continue
        for hex_val in HEX_RE.findall(subject):
            warnings.append(
                f"brand: {shot.get('id')}.subject names a raw hex ({hex_val}); "
                f"colors belong in series_lock and the brand-lock"
            )

    return errors, warnings


# The most words a line can carry at each size and still be read in its window.
WORD_LIMITS = {"display": 6, "headline": 9, "body": 16, "caption": 12}


def check_safe_zones(overlays: list[dict], aspect: str | None) -> list[str]:
    """Type placed by hand where a phone app draws its own buttons over a vertical video."""
    if aspect not in ("9:16", "4:5", "3:4", "2:3"):
        return []
    warnings = []
    for overlay in overlays:
        position = overlay.get("position")
        if not isinstance(position, dict):
            continue
        x, y = position.get("x"), position.get("y")
        if isinstance(y, (int, float)) and (y < 14 or y > 77):
            warnings.append(f"safe zone: overlay {overlay.get('id')} sits at y{y}%, under an app's top bar or caption area on a vertical video; keep it between 14% and 77%")
        if isinstance(x, (int, float)) and x > 80:
            warnings.append(f"safe zone: overlay {overlay.get('id')} sits at x{x}%, under an app's buttons on the right of a vertical video; keep it under 80%")
    return warnings


def check_type(overlays: list[dict]) -> tuple[list[str], list[str]]:
    """Type treatment that cannot render as written, and lines too long for their size."""
    errors: list[str] = []
    warnings: list[str] = []
    for overlay in overlays:
        oid, content = overlay.get("id"), overlay.get("content")
        if not isinstance(content, str):
            continue
        emphasis = overlay.get("emphasis")
        if isinstance(emphasis, str) and emphasis not in content:
            errors.append(f"type: overlay {oid} emphasis '{emphasis}' is not in its content, so nothing would be marked")
        if overlay.get("emphasis_style") and not emphasis:
            errors.append(f"type: overlay {oid} sets emphasis_style with no emphasis")
        if overlay.get("plate") and overlay.get("treatment") != "plate":
            errors.append(f"type: overlay {oid} sets a plate colour without treatment plate")
        if overlay.get("treatment") == "lockup" and (overlay.get("kicker") or overlay.get("emphasis")):
            errors.append(f"type: overlay {oid} is a lockup, which takes no kicker or emphasis")
        words = len(content.split())
        limit = WORD_LIMITS.get(overlay.get("size"))
        if limit and words > limit:
            warnings.append(f"type: overlay {oid} has {words} words at {overlay.get('size')} size; over {limit} it shrinks to fit and is hard to read")
        if overlay.get("case") == "upper" and words > 4:
            warnings.append(f"type: overlay {oid} sets {words} words in capitals; keep capitals to four words or fewer")
        if overlay.get("treatment") == "lockup" and words > 4:
            warnings.append(f"type: overlay {oid} is a lockup with {words} words; a lockup is a name, not a sentence")
    return errors, warnings


def check_text_leak(shots: list[dict], overlays: list[dict]) -> list[str]:
    """On-screen copy repeated inside a shot subject. Text is a separate layer."""
    warnings: list[str] = []
    contents = {
        o.get("id"): o.get("content")
        for o in overlays
        if isinstance(o.get("content"), str) and len(o.get("content", "")) >= 8
    }
    for shot in shots:
        subject = shot.get("subject")
        if not isinstance(subject, str):
            continue
        lowered = subject.lower()
        for oid in as_overlay_ids(shot.get("on_screen_text")):
            content = contents.get(oid)
            if content and content.lower().rstrip(".!?") in lowered:
                warnings.append(
                    f"text: {shot.get('id')}.subject repeats overlay {oid} copy "
                    f"verbatim; on-screen text is composited, never described"
                )
    return warnings


def check_assets(shots: list[dict], known_generators: set[str]) -> list[str]:
    errors: list[str] = []
    if not known_generators:
        return errors
    for shot in shots:
        for entry in (shot.get("assets") or {}).get("generated", []) or []:
            gen = entry.get("generator")
            if isinstance(gen, str) and gen not in known_generators:
                errors.append(
                    f"assets: {shot.get('id')} generated frame names generator "
                    f"'{gen}', which is not in the capability matrix"
                )
            if entry.get("accepted") is True and not entry.get("critique_ref"):
                errors.append(
                    f"assets: {shot.get('id')} has an accepted frame with no "
                    f"critique_ref, which is an unsourced approval"
                )
    return errors


def validate_set(shots_path: Path) -> tuple[list[str], list[str]]:
    """Validate one shots.json plus the siblings it points at."""
    errors: list[str] = []
    warnings: list[str] = []

    shots_data, err = load_json(shots_path)
    if err:
        return ([err], warnings)
    if not isinstance(shots_data, dict):
        return ([f"{shots_path}: top level is not an object"], warnings)

    shots_schema, s_err = load_json(SHOTS_SCHEMA)
    overlays_schema, o_err = load_json(OVERLAYS_SCHEMA)
    if s_err or o_err:
        return ([s_err or o_err], warnings)

    errors += _schema_errors(
        shots_data, Draft202012Validator(shots_schema), "shots.json"
    )

    base = shots_path.parent
    overlays_path = base / "text-overlays.json"
    overlays: list[dict] = []
    if overlays_path.exists():
        overlays_data, ov_err = load_json(overlays_path)
        if ov_err:
            errors.append(f"text-overlays.json: {ov_err}")
        else:
            errors += _schema_errors(
                overlays_data,
                Draft202012Validator(overlays_schema),
                "text-overlays.json",
            )
            overlays = overlays_data.get("overlays", []) or []
    else:
        for shot in shots_data.get("shots", []) or []:
            if as_overlay_ids(shot.get("on_screen_text")):
                errors.append(
                    "reference: shots.json references on-screen text but "
                    "text-overlays.json is missing"
                )
                break

    if errors:
        # Structure-dependent checks assume schema-valid input.
        return (errors, warnings)

    shots = shots_data.get("shots", []) or []
    duration = shots_data.get("project", {}).get("duration_s")

    errors += check_version_features(shots, shots_data.get("version", ""))
    l_err, l_warn = check_long_form(shots_data)
    errors += l_err
    warnings += l_warn

    if isinstance(duration, (int, float)):
        t_err, t_warn = check_timing(shots, float(duration))
        errors += t_err
        warnings += t_warn

    r_err, r_warn = check_references(shots, overlays)
    errors += r_err
    warnings += r_warn
    errors += check_overlay_windows(shots, overlays)

    brand_ref = shots_data.get("brand_lock_ref")
    brand_text: str | None = None
    if isinstance(brand_ref, str):
        brand_path = base / brand_ref
        outside = check_brand_ref(base, brand_ref)
        errors += outside
        if outside:
            pass
        elif brand_path.exists():
            brand_text = brand_path.read_text(encoding="utf-8")
        else:
            errors.append(
                f"brand: brand_lock_ref '{brand_ref}' does not resolve from {base}"
            )
    b_err, b_warn = check_brand_alignment(shots, overlays, brand_text)
    errors += b_err
    warnings += b_warn

    warnings += check_safe_zones(overlays, (shots_data.get("project") or {}).get("aspect"))
    ty_err, ty_warn = check_type(overlays)
    errors += ty_err
    warnings += ty_warn
    warnings += check_text_leak(shots, overlays)
    errors += check_assets(shots, capability_ids())

    return (errors, warnings)


def _resolve_target(raw: str) -> Path | None:
    path = Path(raw)
    if path.is_dir():
        candidate = path / "shots.json"
        return candidate if candidate.exists() else None
    return path if path.exists() else None


def check_brand_ref(base: Path, brand_ref: str) -> list[str]:
    """
    The brand lock is a file inside the run folder. Every tool treats one that is an
    address, or a path that leaves the folder, as missing, so the plan check says it first.
    """
    if folder_ref(base, brand_ref)[1] is None:
        return [f"brand: brand_lock_ref '{brand_ref}' must be a plain path to a file inside {base}: "
                f"not an address, not a hidden file, not an absolute path and not one that leaves the folder"]
    return []


def selftest() -> int:
    """Prove the cross-field checks fire. Fixtures are in-memory, no files touched."""
    ok = True
    cases = [
        ("a brand lock path that leaves the run folder", lambda: check_brand_ref(Path("output"), "../../.ssh/config")),
        ("a brand lock that is an address", lambda: check_brand_ref(Path("output"), "javascript:alert(1)")),
        ("a brand lock that is a hidden file", lambda: check_brand_ref(Path("output"), ".env")),
        ("a brand lock given as an absolute path", lambda: check_brand_ref(Path("output").resolve(), str(Path("output").resolve() / "brand-lock.md"))),
        (
            "end not after start",
            lambda: check_timing(
                [{"id": "shot_01", "start": 5.0, "end": 3.0}], 30.0
            )[0],
        ),
        (
            "gap between shots",
            lambda: check_timing(
                [
                    {"id": "shot_01", "start": 0.0, "end": 2.0},
                    {"id": "shot_02", "start": 4.0, "end": 30.0},
                ],
                30.0,
            )[0],
        ),
        (
            "overlap between shots",
            lambda: check_timing(
                [
                    {"id": "shot_01", "start": 0.0, "end": 5.0},
                    {"id": "shot_02", "start": 3.0, "end": 30.0},
                ],
                30.0,
            )[0],
        ),
        (
            "span disagrees with duration",
            lambda: check_timing(
                [{"id": "shot_01", "start": 0.0, "end": 10.0}], 30.0
            )[0],
        ),
        (
            "dangling on_screen_text",
            lambda: check_references(
                [{"id": "shot_01", "on_screen_text": "text_09"}], []
            )[0],
        ),
        (
            "unreachable overlay",
            lambda: check_references(
                [{"id": "shot_01", "on_screen_text": None}],
                [{"id": "text_01", "shot_id": "shot_01"}],
            )[0],
        ),
        (
            "overlay outside its shot window",
            lambda: check_overlay_windows(
                [{"id": "shot_01", "start": 0.0, "end": 2.0}],
                [
                    {
                        "id": "text_01",
                        "shot_id": "shot_01",
                        "enter": {"at": 0.0},
                        "exit": {"at": 9.0},
                    }
                ],
            ),
        ),
        (
            "off-palette overlay color",
            lambda: check_brand_alignment(
                [],
                [{"id": "text_01", "color": "#ABCDEF"}],
                "## Palette\n\n| Role | Hex |\n|---|---|\n| Ink | `#2A2A32` |\n",
            )[0],
        ),
        (
            "accepted frame with no critique_ref",
            lambda: check_assets(
                [
                    {
                        "id": "shot_01",
                        "assets": {"generated": [{"path": "a.png", "accepted": True}]},
                    }
                ],
                {"flux"},
            ),
        ),
        (
            "unknown generator id",
            lambda: check_assets(
                [
                    {
                        "id": "shot_01",
                        "assets": {
                            "generated": [{"path": "a.png", "generator": "runway-sora"}]
                        },
                    }
                ],
                {"flux"},
            ),
        ),
        (
            "1.2 feature used in a 1.0 file",
            lambda: check_version_features(
                [{"id": "shot_01", "on_screen_text": ["text_01", "text_02"]}], "1.0"
            ),
        ),
    ]

    for label, fn in cases:
        produced = fn()
        if produced:
            print(f"  ok    selftest: {label} is caught")
        else:
            print(f"  FAIL  selftest: {label} was not caught")
            ok = False

    # project.seed is optional: an integer, null, or absent. Anything else fails.
    shots_schema, _ = load_json(SHOTS_SCHEMA)
    validator = Draft202012Validator(shots_schema)
    base = {
        "version": "1.2",
        "project": {"title": "Seed", "duration_s": 2, "aspect": "9:16"},
        "brand_lock_ref": "brand-lock.snapshot.md",
        "series_lock": {"character": "c", "environment": "e", "lighting": "l", "color_grade": "g"},
        "shots": [{
            "id": "shot_01", "beat": "hook", "start": 0.0, "end": 2.0, "framing": "MCU",
            "angle": "eye-level", "motion": "static", "subject": "s",
            "environment_ref": "series_lock.environment", "lighting_ref": "series_lock.lighting",
            "on_screen_text": None, "vo": None, "rationale": "r",
        }],
    }
    for label, seed, should_pass in (
        ("an integer project.seed is accepted", 2840193, True),
        ("a null project.seed is accepted", None, True),
        ("a string project.seed is rejected", "2840193", False),
    ):
        doc = json.loads(json.dumps(base))
        doc["project"]["seed"] = seed
        passed = not list(validator.iter_errors(doc))
        if passed == should_pass:
            print(f"  ok    selftest: {label}")
        else:
            print(f"  FAIL  selftest: {label}")
            ok = False

    # project.audio and shot.sfx are optional intent. A file without them is unchanged.
    for label, audio, sfx, should_pass in (
        ("a project.audio block and a shot sfx are accepted",
         {"music": "slow, sparse piano", "sfx": None, "clips_have_sound": False}, "a kettle clicks off", True),
        ("an empty project.audio and a null sfx are accepted", {}, None, True),
        ("a non-boolean clips_have_sound is rejected", {"clips_have_sound": "yes"}, None, False),
        ("an unknown key in project.audio is rejected", {"voiceover": "warm"}, None, False),
        ("an empty shot sfx is rejected", {}, "", False),
    ):
        doc = json.loads(json.dumps(base))
        doc["project"]["audio"] = audio
        doc["shots"][0]["sfx"] = sfx
        passed = not list(validator.iter_errors(doc))
        if passed == should_pass:
            print(f"  ok    selftest: {label}")
        else:
            print(f"  FAIL  selftest: {label}")
            ok = False

    # Long form, version 1.3. Each case breaks one rule of a plan that otherwise passes.
    def long_plan() -> dict:
        return {
            "version": "1.3",
            "project": {"title": "t", "duration_s": 16, "aspect": "16:9", "form": "long", "kind": "scene",
                        "lenses_mm": [28, 40, 85]},
            "scenes": [{"id": "scene_01", "title": "The offer", "hour": "dusk", "light": "low sun from the left",
                        "place": "lock_kitchen", "who": [{"lock": "lock_mara", "side": "left"}]}],
            "locks": [
                {"id": "lock_mara", "kind": "character", "name": "Mara", "sentence": "A woman of forty in a wax jacket."},
                {"id": "lock_kitchen", "kind": "place", "name": "The kitchen", "sentence": "A farmhouse kitchen."},
            ],
            "shots": [
                {"id": "shot_001", "start": 0, "end": 5, "scene": "scene_01", "setup": "master", "lens_mm": 28,
                 "locks": ["lock_mara", "lock_kitchen"]},
                {"id": "shot_002", "start": 5, "end": 9, "scene": "scene_01", "setup": "over-shoulder", "lens_mm": 40,
                 "derives_from": "shot_001"},
                {"id": "shot_003", "start": 9, "end": 13, "scene": "scene_01", "setup": "over-shoulder", "lens_mm": 40,
                 "derives_from": "shot_001"},
                {"id": "shot_004", "start": 13, "end": 16, "scene": "scene_01", "setup": "single", "lens_mm": 85,
                 "locks": ["lock_mara"], "speech": {"speaker": "Mara", "line": "It was never for sale.", "on_camera": True}},
            ],
        }

    def broken(change) -> list[str]:
        doc = long_plan()
        change(doc)
        found, noted = check_long_form(doc)
        return found + noted

    def at(doc: dict, shot: int, **fields) -> None:
        doc["shots"][shot].update(fields)

    long_cases = [
        ("a long-form field in a 1.2 file", lambda d: d.update(version="1.2")),
        ("a shot in a scene that does not exist", lambda d: at(d, 1, scene="scene_09")),
        ("a shot with no scene in a long piece", lambda d: d["shots"][1].pop("scene")),
        ("a shot that shows a lock that does not exist", lambda d: at(d, 0, locks=["lock_tomas"])),
        ("a scene set in a place that is not a lock", lambda d: d["scenes"][0].update(place="lock_barn")),
        ("a scene that names a person who is not a lock", lambda d: d["scenes"][0].update(who=[{"lock": "lock_tomas"}])),
        ("a duplicate lock id", lambda d: d["locks"].append(dict(d["locks"][0]))),
        ("coverage that derives from a shot that does not exist", lambda d: at(d, 1, derives_from="shot_099")),
        ("coverage that derives from another scene's shot",
         lambda d: (d["scenes"].append({"id": "scene_02", "title": "x", "hour": "night", "light": "one lamp"}),
                    at(d, 1, scene="scene_02"))),
        ("a scene with no master", lambda d: at(d, 0, setup="single")),
        ("an over-shoulder with no partner", lambda d: at(d, 2, setup="reaction")),
        ("a lens outside the piece's set", lambda d: at(d, 3, lens_mm=135)),
        ("a line on camera too long for its shot",
         lambda d: d["shots"][3]["speech"].update(line="It was never for sale and you knew that when you came up the road")),
        ("a lock that changes state from a scene that does not exist",
         lambda d: d["locks"][0].update(states=[{"from_scene": "scene_07", "state": "coat torn"}])),
        ("a long piece with no scenes", lambda d: (d.pop("scenes"), [s.pop("scene") for s in d["shots"]])),
        ("a story_order on some scenes and not on others",
         lambda d: (d["scenes"].append({"id": "scene_02", "title": "x", "hour": "night", "light": "one lamp"}),
                    d["scenes"][0].update(story_order=2))),
        ("a shot with no scene in a plan that has scenes and no form",
         lambda d: (d["project"].pop("form", None), d["shots"][1].pop("scene"))),
    ]
    card = long_plan()
    card["shots"][3].pop("scene")
    card["shots"][3]["source"] = {"type": "design", "card": "mark"}
    if not check_long_form(card)[0]:
        print("  ok    selftest: a drawn card needs no scene")
    else:
        print("  FAIL  selftest: a drawn card should need no scene")
        ok = False
    for label, change in long_cases:
        if broken(change):
            print(f"  ok    selftest: catches {label}")
        else:
            print(f"  FAIL  selftest: missed {label}")
            ok = False

    def five_lenses(doc: dict) -> None:
        doc["project"].pop("lenses_mm")
        doc["shots"].append({"id": "shot_005", "start": 16, "end": 17, "scene": "scene_01", "lens_mm": 18})
        for shot, lens in zip(doc["shots"], (24, 28, 40, 85, 135)):
            shot["lens_mm"] = lens

    if broken(five_lenses):
        print("  ok    selftest: catches five focal lengths in one piece")
    else:
        print("  FAIL  selftest: missed five focal lengths in one piece")
        ok = False

    found, noted = check_long_form(long_plan())
    if found or noted:
        print(f"  FAIL  selftest: a clean long-form plan should pass, got: {found + noted}")
        ok = False
    else:
        print("  ok    selftest: a clean long-form plan passes")
    short = {"version": "1.2", "project": {"title": "t", "duration_s": 30, "aspect": "9:16"},
             "shots": [{"id": "shot_01", "start": 0, "end": 30}]}
    if check_long_form(short) == ([], []):
        print("  ok    selftest: a 1.2 plan with no long-form fields is left alone")
    else:
        print("  FAIL  selftest: a 1.2 plan with no long-form fields should pass untouched")
        ok = False

    clean, clean_warn = check_timing(
        [
            {"id": "shot_01", "start": 0.0, "end": 2.0},
            {"id": "shot_02", "start": 2.0, "end": 30.0},
        ],
        30.0,
    )
    if clean or clean_warn:
        print(f"  FAIL  selftest: a clean shot list should pass, got: {clean + clean_warn}")
        ok = False
    else:
        print("  ok    selftest: a clean shot list passes")

    print()
    print("Selftest passed." if ok else "Selftest FAILED.")
    return 0 if ok else 1


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("Usage: python tools/validate_shots.py <output-dir|shots.json> [...]")
        print("       python tools/validate_shots.py --examples")
        print("       python tools/validate_shots.py --selftest")
        return 2

    if "--selftest" in args:
        return selftest()

    if "--examples" in args:
        targets = sorted(EXAMPLES_DIR.glob("*/shots.json")) + sorted(LONG_FORM_EXAMPLES_DIR.glob("*/shots.json"))
        if not targets:
            print(f"ERROR: no bundled examples found under {EXAMPLES_DIR}")
            return 1
    else:
        targets = []
        for raw in args:
            resolved = _resolve_target(raw)
            if resolved is None:
                print(f"  FAIL  {raw}")
                print("        - no shots.json found at this path")
                return 1
            targets.append(resolved)

    print(f"Validating {len(targets)} storyboard set(s)")
    print()

    total_errors = 0
    total_warnings = 0
    for shots_path in targets:
        try:
            rel = shots_path.relative_to(REPO_ROOT)
        except ValueError:
            rel = shots_path
        errors, warnings = validate_set(shots_path)
        total_warnings += len(warnings)
        if not errors:
            print(f"  ok    {rel}")
        else:
            total_errors += len(errors)
            print(f"  FAIL  {rel}")
            for err in errors:
                print(f"        - {err}")
        for warn in warnings:
            print(f"  warn  {rel}: {warn}")

    print()
    if total_errors == 0:
        print(f"All storyboard sets valid ({total_warnings} warning(s)).")
        return 0
    print(f"FAILED: {total_errors} error(s) across storyboard sets.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
