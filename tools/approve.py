#!/usr/bin/env python3
"""Record that a person approved a plan or a set of frames.

A critique is a model's review. It is not a person saying yes. This tool writes the
second thing down: who approved, when, and exactly what they approved, by hash.

  approve.py output/ --by "Dana Reyes"                  approve the plan (shots.json)
  approve.py output/ --by "Dana Reyes" --what frames    approve the accepted frames
  approve.py output/ --by "Dana Reyes" --what delivery  approve the pictures and the clips that ship
  approve.py output/ --by "Dana Reyes" --note "ok to shoot"
  approve.py output/ --list                             every approval, and if it still holds
  approve.py --selftest

Each approval is one new file in output/approvals/. Nothing is edited, so run.json and
the pinned plan are left alone. An approval holds while shots.json, the on-screen text and
the brand lock have the hashes they had. An approval of the frames also needs each shot's
latest critique and reviewed image to match, and that image to be the one the board and
the export use: a newer frame nobody has checked ends it. `sk validate` and the board say when one no longer holds.

An approval of the delivery is for the end: every picture in use was accepted by a check,
and the person has watched every clip in use, because no check watches clips. It names each
clip by hash, and `sk deliver` ships those files and nothing else.

What this is not. The name is whatever was typed. It is a record, not a signature, and
it does not prove who was at the keyboard.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shotkit import (  # noqa: E402
    ISO_INSTANT_RE, RUN_ID_RE, Stop, critique_paths, files_named, find_clip, find_frame, folder_ref, iso_instant, links_work, load_json,
    other_clips, own_file, own_folder, sha256_file, twin_pictures,
)

WHAT = ("plan", "frames", "delivery")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def _latest_critiques(out_dir: Path) -> dict[str, dict]:
    """Each shot's latest critique, read straight from the critique files."""
    latest: dict[str, dict] = {}
    for path in critique_paths(out_dir):
        doc, err = load_json(path)
        if err or not isinstance(doc, dict) or not isinstance(doc.get("shot_id"), str):
            continue
        number = doc.get("round") if isinstance(doc.get("round"), int) else 1
        if doc["shot_id"] in latest and latest[doc["shot_id"]]["round"] >= number:
            continue
        latest[doc["shot_id"]] = {
            "round": number,
            "verdict": doc.get("verdict"),
            "critique_ref": str(path.relative_to(out_dir)),
            "critique_sha256": sha256_file(path),
            "image_ref": doc.get("image_ref"),
            "image_sha256": doc.get("image_sha256"),
        }
    return latest


def _reviewed_image_matches(out_dir: Path, critique: dict) -> bool:
    ref, expected = critique["image_ref"], critique["image_sha256"]
    if not isinstance(ref, str) or not isinstance(expected, str):
        return False
    path = out_dir / ref
    try:
        return own_file(out_dir, path) and sha256_file(path) == expected
    except OSError:
        return False


def _in_use_problem(out_dir: Path, shot_id: str, critique: dict) -> str | None:
    """Why the picture the board and the export use is not the one that was checked, or None."""
    if any(shot == shot_id for _, shot, _ in twin_pictures(out_dir)):
        return f"{shot_id} has two pictures in one round"
    if not _reviewed_image_matches(out_dir, critique):
        return f"{shot_id}'s reviewed image is missing or changed"
    in_use = find_frame(out_dir, shot_id)
    # By its bytes, not its path: the same file can be spelled .PNG or .png on a Mac.
    if in_use is not None and sha256_file(in_use) != critique["image_sha256"]:
        return f"{shot_id} now uses {in_use.relative_to(out_dir)}, which nobody has checked"
    return None


def _pins(out_dir: Path) -> dict[str, str | None]:
    """The hashes of the on-screen text and the brand lock. None for a file this run does not have,
    so one that is added later is a change too."""
    shots, _ = load_json(out_dir / "shots.json")
    lock = folder_ref(out_dir, (shots or {}).get("brand_lock_ref") if isinstance(shots, dict) else None,
                      "brand-lock.snapshot.md")[1]
    files = {"text_overlays_sha256": out_dir / "text-overlays.json", "brand_lock_sha256": lock}
    return {key: sha256_file(path) if path is not None and own_file(out_dir, path) else None
            for key, path in files.items()}


def _media_pin(out_dir: Path) -> str | None:
    """The hash of the list of the user's own media. A deck names a clip from it."""
    path = out_dir / "media" / "media.json"
    return sha256_file(path) if own_file(out_dir, path) else None


def clips_in_use(out_dir: Path) -> dict[str, dict]:
    """The clip each shot uses, by path and hash. A shot with none is not in it."""
    found = {s: find_clip(out_dir, s) for s in _shot_ids(out_dir)}
    return {s: {"path": str(p.relative_to(out_dir)), "sha256": sha256_file(p)} for s, p in found.items() if p}


def _empty_shots(out_dir: Path) -> tuple[list[str], list[str]]:
    """Shots with no picture and no clip: (those the plan needs, those it marks optional)."""
    doc, _ = load_json(out_dir / "shots.json")
    optional = {s.get("id") for s in (doc or {}).get("shots") or [] if isinstance(s, dict) and s.get("optional") is True}
    empty = [s for s in _shot_ids(out_dir) if not find_frame(out_dir, s) and not find_clip(out_dir, s)]
    return [s for s in empty if s not in optional], [s for s in empty if s in optional]


def delivery_errors(out_dir: Path) -> list[str]:
    """What keeps a run from being delivered: the plan's own errors, then the run's. A picture
    from an old round may be gone. The ones in use may not, which status() sees to."""
    from validate_provenance import validate_tree  # here, because that module reads this one
    from validate_shots import validate_set

    plan, _ = load_json(out_dir / "shots.json")
    ref = plan.get("brand_lock_ref") if isinstance(plan, dict) else None
    if isinstance(ref, str) and os.path.normpath(ref).lower().startswith("export" + os.sep):
        return [f"the brand lock is {ref}, and export/ is where finished files go. Keep it somewhere else"]
    return validate_set(out_dir / "shots.json")[0] or validate_tree(out_dir, frames_optional=True, with_approvals=False).errors


def _shot_ids(out_dir: Path) -> list[str]:
    doc, err = load_json(out_dir / "shots.json")
    if err or not isinstance(doc, dict):
        return []
    return [s["id"] for s in doc.get("shots") or [] if isinstance(s, dict) and isinstance(s.get("id"), str)]


def read_approvals(out_dir: Path) -> tuple[list[dict], list[str]]:
    """Every approval file, oldest first, with what is wrong with any that is malformed."""
    folder = out_dir / "approvals"
    docs: list[dict] = []
    errors: list[str] = []
    if not folder.is_dir():
        return docs, errors
    for path in sorted(folder.glob("*.json")):
        rel = f"approvals/{path.name}"
        doc, err = load_json(path)
        if err or not isinstance(doc, dict):
            errors.append(f"{rel}: {err or 'is not a JSON object'}")
            continue
        problems = []
        if not isinstance(doc.get("by"), str) or not doc["by"].strip():
            problems.append("'by' is missing")
        if doc.get("what") not in WHAT:
            problems.append("'what' must be plan, frames or delivery")
        if not isinstance(doc.get("at"), str) or not ISO_INSTANT_RE.match(doc["at"]):
            problems.append("'at' must be a UTC time like 2026-01-31T09:00:00Z")
        if not isinstance(doc.get("shots_sha256"), str) or not SHA_RE.match(doc["shots_sha256"]):
            problems.append("'shots_sha256' must be a SHA-256")
        if doc.get("what") in ("frames", "delivery") and not isinstance(doc.get("frames"), dict):
            problems.append(f"a {doc['what']} approval needs 'frames'")
        if doc.get("what") == "delivery" and not isinstance(doc.get("clips"), dict):
            problems.append("a delivery approval needs 'clips'")
        if problems:
            errors.append(f"{rel}: " + "; ".join(problems))
            continue
        doc["_ref"] = rel
        docs.append(doc)
    # By time, then by the number a second approval in the same second gets: x.json, x-2.json, x-10.json.
    docs.sort(key=lambda d: (d["at"], int((re.search(r"-(\d+)\.json$", d["_ref"]) or [0, 1])[1])))
    return docs, errors


def status(out_dir: Path) -> tuple[list[dict], list[str]]:
    """Approvals with `holds` and `why` filled in, and the malformed-file errors."""
    docs, errors = read_approvals(out_dir)
    if not docs:
        return docs, errors
    run_doc, _ = load_json(out_dir / "run.json")
    run_id = run_doc.get("run_id") if isinstance(run_doc, dict) else None
    shots_path = out_dir / "shots.json"
    shots_now = sha256_file(shots_path) if shots_path.is_file() else None
    latest = _latest_critiques(out_dir)
    pins = _pins(out_dir)
    checked_images: dict[str, str | None] = {}
    for doc in docs:
        why = []
        if doc.get("run_id") and run_id and doc["run_id"] != run_id:
            why.append("it belongs to another run")
        if doc["shots_sha256"] != shots_now:
            why.append("the plan has changed since")
        # Approvals written before 3.10.2 do not name these two, so they are not held to them.
        for key, name in (("text_overlays_sha256", "the on-screen text"), ("brand_lock_sha256", "the brand lock")):
            if key in doc and doc[key] != pins.get(key):
                why.append(f"{name} has changed since")
        if doc["what"] == "delivery":
            now_clips = clips_in_use(out_dir)
            for shot_id in sorted(set(now_clips) | set(doc["clips"])):
                if now_clips.get(shot_id) != doc["clips"].get(shot_id):
                    why.append(f"{shot_id}'s clip has changed since")
            why += [f"{path} was added since" for path in other_clips(out_dir, _shot_ids(out_dir))[0]]
            if doc.get("media_sha256") != _media_pin(out_dir):
                why.append("the list of your own media has changed since")
            with_frame = {s for s in _shot_ids(out_dir) if find_frame(out_dir, s)}
            why += [f"{s} has a picture it did not have" for s in sorted(with_frame - set(doc["frames"]))]
            why += [f"{s} has no picture any more" for s in sorted(set(doc["frames"]) - with_frame)]
        if doc["what"] in ("frames", "delivery"):
            for shot_id, was in sorted(doc["frames"].items()):
                now = latest.get(shot_id)
                if not now or now.get("critique_sha256") != (was or {}).get("critique_sha256"):
                    why.append(f"{shot_id} has changed since")
                    continue
                if shot_id not in checked_images:
                    checked_images[shot_id] = _in_use_problem(out_dir, shot_id, now)
                if checked_images[shot_id]:
                    why.append(checked_images[shot_id])
            # In a delivery a shot can be a clip whose frame is gone and whose old check is not.
            extra = sorted(set(latest) - set(doc["frames"])) if doc["what"] == "frames" else []
            if extra:
                why.append("it does not cover " + ", ".join(extra))
        doc["holds"] = not why
        doc["why"] = "; ".join(why)
    return docs, errors


def approve(out_dir: Path, by: str, what: str, note: str | None, at: str | None = None) -> Path:
    by = (by or "").strip()
    if not by:
        raise Stop("say who is approving: --by \"Name\"")
    if what not in WHAT:
        raise Stop("--what is plan, frames or delivery")
    shots_path = out_dir / "shots.json"
    if not shots_path.is_file():
        raise Stop(f"no shots.json in {out_dir}")
    run_doc, _ = load_json(out_dir / "run.json")
    run_id = run_doc.get("run_id") if isinstance(run_doc, dict) else None
    if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
        raise Stop(f"no run.json with a run id in {out_dir}. An approval has to name the run it is for.")
    doc: dict = {
        "version": "1.0",
        "run_id": run_id,
        "by": by,
        "at": at or iso_instant(),
        "what": what,
        "shots_sha256": sha256_file(shots_path),
        **_pins(out_dir),
    }
    if note and note.strip():
        doc["note"] = note.strip()
    if what in ("frames", "delivery"):
        from validate_provenance import validate_tree  # here, because that module reads this one

        chain_errors = (delivery_errors(out_dir) if what == "delivery"
                        else validate_tree(out_dir, frames_optional=True, with_approvals=False).errors)
        latest, shot_ids = _latest_critiques(out_dir), _shot_ids(out_dir)
        if chain_errors:
            raise Stop(f"the run does not pass its checks, so its {what} cannot be approved. "
                       f"First: {chain_errors[0].splitlines()[0]}. Run: sk validate {out_dir}")
        if what == "delivery":
            needed, _ = _empty_shots(out_dir)
            if needed or not shot_ids:
                raise Stop("a delivery needs a picture or a clip for every shot. Still to make: "
                           + (", ".join(needed) or "every shot"))
            rivals = other_clips(out_dir, shot_ids)[0]
            if rivals:
                raise Stop("a delivery needs one clip for a shot, so it is clear which was watched. "
                           f"Not used, and beside or newer than the one that is: {', '.join(rivals)}. Move it out of clips/")
            doc["clips"] = clips_in_use(out_dir)
            doc["media_sha256"] = _media_pin(out_dir)
            # A shot that is only a clip has no frame for a check to accept. The person's yes covers it.
            shot_ids = [s for s in shot_ids if find_frame(out_dir, s)]
        open_shots = [s for s in shot_ids if (latest.get(s) or {}).get("verdict") != "ACCEPT"]
        if open_shots or (not shot_ids and what == "frames"):
            raise Stop("frames can be approved when every shot's latest critique is ACCEPT. Still open: "
                       + (", ".join(open_shots) or "every shot"))
        unavailable = [s for s in shot_ids if not _reviewed_image_matches(out_dir, latest[s])]
        if unavailable:
            raise Stop("frames can be approved when their reviewed images match. Missing or changed: "
                       + ", ".join(unavailable))
        problems = [p for p in (_in_use_problem(out_dir, s, latest[s]) for s in shot_ids) if p]
        if problems:
            raise Stop("frames can be approved when the pictures in use are the ones that were checked: "
                       + "; ".join(problems))
        doc["frames"] = {s: {k: latest[s][k] for k in ("round", "critique_ref", "critique_sha256")} for s in shot_ids}
    folder = own_folder(out_dir, out_dir / "approvals")
    folder.mkdir(exist_ok=True)
    stamp = re.sub(r"[-:]", "", doc["at"])
    path = folder / f"{stamp}-{what}.json"
    n = 2
    while path.exists() or path.is_symlink():
        path = folder / f"{stamp}-{what}-{n}.json"
        n += 1
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def show(out_dir: Path) -> int:
    docs, errors = status(out_dir)
    for err in errors:
        print(f"  FAIL  {err}")
    if not docs and not errors:
        print("No approvals recorded.")
        return 0
    for doc in docs:
        state = "holds" if doc["holds"] else "no longer holds: " + doc["why"]
        note = f"  \"{doc['note']}\"" if doc.get("note") else ""
        print(f"  {doc['what']:<6} {doc['by']}, {doc['at']}. {state}{note}")
    return 1 if errors else 0


def selftest() -> int:
    worked = Path(__file__).resolve().parent.parent / "skills" / "visual-asset-critic" / "examples" / "worked-run"
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "run"
        shutil.copytree(worked, run)
        before = {p.name: sha256_file(p) for p in (run / "run.json", run / "shots.json")}
        plan = approve(run, "Dana Reyes", "plan", "ok to shoot", at="2026-01-31T09:00:00Z")
        frames = approve(run, "Dana Reyes", "frames", None, at="2026-01-31T09:05:00Z")
        after = {p.name: sha256_file(p) for p in (run / "run.json", run / "shots.json")}
        checks.append(("an approval is a new file and run.json and shots.json are untouched",
                       plan.is_file() and frames.is_file() and before == after))
        docs, errors = status(run)
        checks.append(("a fresh approval holds", len(docs) == 2 and not errors and all(d["holds"] for d in docs)))
        reviewed = run / "frames" / "round-2" / "shot_02.png"
        reviewed_bytes = reviewed.read_bytes()
        reviewed.write_bytes(reviewed_bytes + b"changed")
        by_what = {d["what"]: d for d in status(run)[0]}
        checks.append(("an approval no longer holds when reviewed image bytes change",
                       not by_what["frames"]["holds"] and by_what["plan"]["holds"]))
        reviewed.unlink()
        by_what = {d["what"]: d for d in status(run)[0]}
        checks.append(("an approval no longer holds when a reviewed image is missing",
                       not by_what["frames"]["holds"] and by_what["plan"]["holds"]))
        try:
            approve(run, "Dana Reyes", "frames", None)
            refused = False
        except Stop as stop:
            refused = "shot_02" in str(stop)
        checks.append(("frames cannot be approved when a reviewed image is missing", refused))
        reviewed.write_bytes(reviewed_bytes)
        again = approve(run, "Dana Reyes", "plan", None, at="2026-01-31T09:00:00Z")
        checks.append(("a second approval in the same second gets its own file", again != plan and again.is_file()))
        try:
            approve(run, "  ", "plan", None)
            named = False
        except Stop:
            named = True
        checks.append(("an approval with no name is refused", named))

        same = [approve(run, f"Person {n}", "plan", None, at="2026-01-31T09:20:00Z") for n in range(12)]
        order = [d["by"] for d in read_approvals(run)[0] if d["at"] == "2026-01-31T09:20:00Z"]
        checks.append(("approvals in the same second keep the order they were given in", order == [f"Person {n}" for n in range(12)]))
        for path in same:
            path.unlink()

        clips = Path(tmp) / "clips"
        shutil.copytree(worked, clips)
        (clips / "clips/round-1").mkdir(parents=True)
        (clips / "clips/round-2").mkdir()
        for name in ("round-1/shot_01.mp4", "round-2/shot_01.mp4", "round-2/shot_02 final.mov"):
            (clips / "clips" / name).write_bytes(name.encode())
        checks.append(("an older clip is no rival, and a clip named for no shot is found",
                       other_clips(clips, _shot_ids(clips)) == ([], ["clips/round-2/shot_02 final.mov"])))
        approve(clips, "Dana Reyes", "delivery", None)
        plan_text = (clips / "shots.json").read_text()
        (clips / "shots.json").write_text(plan_text.replace('"framing"', '"framingg"', 1))
        checks.append(("a plan that fails its own checks cannot be delivered", any("framing" in e for e in delivery_errors(clips))))
        (clips / "shots.json").write_text(plan_text.replace('"brand-lock.snapshot.md"', '"frames/../Export/brand.md"', 1))
        checks.append(("a brand lock kept among the finished files cannot be delivered", "finished files" in delivery_errors(clips)[0]))
        (clips / "shots.json").write_text(plan_text)
        checks.append(("an approval of the delivery holds", status(clips)[0][-1]["holds"]))
        (clips / "clips/round-2/shot_01.mov").write_bytes(b"another take")
        checks.append(("a second clip beside it ends the approval", "shot_01.mov" in status(clips)[0][-1]["why"]))
        try:
            approve(clips, "Dana Reyes", "delivery", None)
            rival = ""
        except Stop as stop:
            rival = str(stop)
        checks.append(("and a new approval waits until one of them goes", "shot_01.mov" in rival))

        latest_round = max(int(p.parent.name.split("-")[1]) for p in run.glob("critiques/round-*/shot_01.critique.json"))
        target = run / "critiques" / f"round-{latest_round}" / "shot_01.critique.json"
        target.write_text(target.read_text() + "\n")
        by_what = {d["what"]: d for d in status(run)[0] if d["_ref"] != f"approvals/{again.name}"}
        checks.append(("a frames approval stops holding when a shot's critique changes",
                       not by_what["frames"]["holds"] and by_what["plan"]["holds"]))

        shots = run / "shots.json"
        shots.write_text(shots.read_text() + "\n")
        checks.append(("a plan approval stops holding when shots.json changes",
                       not [d for d in status(run)[0] if d["what"] == "plan"][0]["holds"]))

        (run / "approvals" / "bad.json").write_text('{"by": "", "what": "film"}')
        checks.append(("a malformed approval file is reported", any("bad.json" in e for e in status(run)[1])))

    # The picture in use has to be the picture that was checked.
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "run"
        shutil.copytree(worked, run)
        approve(run, "Dana Reyes", "plan", None)
        approve(run, "Dana Reyes", "frames", None)

        def held() -> dict[str, dict]:
            return {d["what"]: d for d in status(run)[0]}

        def refusal() -> str:
            try:
                approve(run, "Dana Reyes", "frames", None).unlink()
                return ""
            except Stop as stop:
                return str(stop)

        newer = run / "frames" / "round-3" / "shot_02.png"
        newer.parent.mkdir()
        newer.write_bytes((run / "frames" / "round-1" / "shot_01.png").read_bytes())
        now = held()
        checks.append(("a newer frame nobody checked ends a frames approval, and not the plan's",
                       not now["frames"]["holds"] and "round-3" in now["frames"]["why"] and now["plan"]["holds"]))
        checks.append(("frames are not approved while a newer frame is unchecked", bool(refusal())))
        shutil.rmtree(newer.parent)
        checks.append(("the approval holds again once that frame is gone", held()["frames"]["holds"]))

        twin = run / "frames" / "round-2" / "shot_02.jpg"
        twin.write_bytes((run / "frames" / "round-1" / "shot_01.png").read_bytes())
        now = held()["frames"]
        checks.append(("a second picture for one shot in one round ends a frames approval",
                       not now["holds"] and "two pictures" in now["why"]))
        checks.append(("frames are not approved while a shot has two pictures in one round", bool(refusal())))
        twin.unlink()

        for name, words in (("text-overlays.json", "on-screen text"), ("brand-lock.snapshot.md", "brand lock")):
            path = run / name
            was = path.read_bytes()
            path.write_bytes(was + b"\n")
            now = held()
            checks.append((f"both approvals end when the {words} changes",
                           all(not d["holds"] and words in d["why"] for d in now.values())))
            path.write_bytes(was)
        text = run / "text-overlays.json"
        words = text.read_bytes()
        text.unlink()
        bare = approve(run, "Dana Reyes", "plan", None)
        text.write_bytes(words)
        checks.append(("text added after an approval ends it",
                       not next(d for d in status(run)[0] if d["_ref"] == f"approvals/{bare.name}")["holds"]))
        bare.unlink()
        # A camera's spelling counts on every disk, and finds each file once.
        from board import read_clips, read_frames  # here, because that module reads this one
        (run / "clips/round-1").mkdir(parents=True, exist_ok=True)
        (run / "clips/round-1/shot_02.MOV").write_bytes(b"a clip")
        clip = find_clip(run, "shot_02")
        checks.append(("a clip with a capital extension is found, once",
                       clip is not None and len(read_clips(run, "shot_02")) == 1 and other_clips(run, ["shot_02"]) == ([], [])))
        shutil.rmtree(run / "clips/round-1")
        (run / "outside.png").write_bytes(b"not a frame")
        checks.append(("a name that climbs out of the folder finds nothing", not any(
            files_named(run / "frames/round-1", name, ("png",))
            for name in ("../outside", "../../outside", "shot_01/../../../outside", str(run / "outside"), "", ".."))))
        (run / "outside.png").unlink()
        # The same file under a capital extension is still the picture that was checked.
        (run / "frames/round-2/shot_02.png").rename(run / "frames/round-2/shot_02.PNG")
        critique = run / "critiques/round-2/shot_02.critique.json"
        was = critique.read_text()
        critique.write_text(was.replace("round-2/shot_02.png", "round-2/shot_02.PNG"))
        checks.append(("a picture with a capital extension can be approved", not refusal()))
        checks.append(("and it is the one in use, on the board too", find_frame(run, "shot_02").parent.name == "round-2"
                       and [f["round"] for f in read_frames(run, "shot_02", False)] == [1, 2]))
        critique.write_text(was)
        (run / "frames/round-2/shot_02.PNG").rename(run / "frames/round-2/shot_02.png")
        # An approval from before 3.10.2 names neither file, and is held only to what it names.
        for path in (run / "approvals").glob("*.json"):
            doc = json.loads(path.read_text())
            doc.pop("text_overlays_sha256"), doc.pop("brand_lock_sha256")
            path.write_text(json.dumps(doc))
        checks.append(("an approval written before 3.10.2 still holds", all(d["holds"] for d in held().values())))

    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "run"
        shutil.copytree(worked, run)
        for path in run.glob("critiques/round-*/shot_02.critique.*"):
            path.unlink()
        for path in run.glob("frames/round-*/shot_02.*"):
            path.unlink()
        try:
            approve(run, "Dana Reyes", "frames", None)
            refused = False
        except Stop as stop:
            refused = "shot_02" in str(stop)
        checks.append(("frames are not approved while a shot is still open", refused))

        away = Path(tmp) / "away"
        away.mkdir()
        shutil.rmtree(run / "approvals", ignore_errors=True)
        kept = True
        if links_work(Path(tmp)):
            (run / "approvals").symlink_to(away, target_is_directory=True)
            try:
                approve(run, "Dana Reyes", "plan", None)
                kept = False
            except Stop as stop:
                kept = "link out" in str(stop) and not any(away.iterdir())
        checks.append(("an approval is not written through a link out of the run folder", kept))

    ok = True
    for label, passed in checks:
        print(f"  {'ok  ' if passed else 'FAIL'}  selftest: {label}")
        ok = ok and passed
    print()
    print("Selftest passed." if ok else "Selftest FAILED.")
    return 0 if ok else 1


def main() -> int:
    p = argparse.ArgumentParser(description="Record that a person approved a plan or a set of frames.")
    p.add_argument("output_dir", nargs="?", type=Path, help="Folder that holds shots.json and run.json")
    p.add_argument("--by", help="Who is approving")
    p.add_argument("--what", default="plan", choices=WHAT, help="plan (default), frames, or delivery: every picture and clip that ships")
    p.add_argument("--note", help="A line to keep with the approval")
    p.add_argument("--list", action="store_true", help="Show every approval and whether it still holds")
    p.add_argument("--selftest", action="store_true", help="Prove the tool's guarantees")
    args = p.parse_args()
    if args.selftest:
        return selftest()
    if not args.output_dir:
        p.print_usage()
        return 2
    try:
        if args.list or not args.by:
            return show(args.output_dir)
        path = approve(args.output_dir, args.by, args.what, args.note)
    except Stop as stop:
        print(f"shotkit: {stop}", file=sys.stderr)
        return 1
    print(f"Recorded: {args.by} approved the {args.what}. {path}")
    if args.what == "delivery":
        clips = json.loads(path.read_text(encoding="utf-8"))["clips"]
        if clips:
            print(f"  This says {args.by} has watched: {', '.join(c['path'] for c in clips.values())}")
        strays = other_clips(args.output_dir, _shot_ids(args.output_dir))[1]
        if strays:
            print(f"  Named for no shot in the plan, so not delivered: {', '.join(strays[:5])}"
                  + (f" and {len(strays) - 5} more" if len(strays) > 5 else ""))
        left = _empty_shots(args.output_dir)[1]
        if left:
            print(f"  Optional shots with nothing in them, so not delivered: {', '.join(left)}")
        print(f"  Next: sk deliver {args.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
