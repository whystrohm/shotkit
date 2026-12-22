#!/usr/bin/env python3
"""Ship exactly the pictures and clips a person approved, and let anyone check it later.

  approve.py output/ --by "Dana Reyes" --what delivery   first: a person approves what ships
  deliver.py output/                    the deck and the editor's files, from those files only
  deliver.py output/ deck edit cut stills
  deliver.py output/ --check            say whether it could ship, and write nothing
  deliver.py --verify <delivery folder> check a delivery on any computer, with no run folder
  deliver.py --selftest

`sk export` makes drafts from whatever is newest. This does not. It copies the approved
files into an empty folder, makes the deck and the rest from that folder, and so has no
other picture to pick up. It then looks inside the deck, checks the run again, and only
then puts the finished folder in place: output/export/deliveries/<id>/. A finished
delivery is never written to again. The same approval and the same files asked for give
the same id, and a second run checks the first one and points to it.

The deck leaves out the team's own notes: what the critic said, flags, why a picture was
picked and what it was picked over. The plan's words, such as why a shot is there, stay.

A deck holds a smaller copy of a large frame, so it can be emailed. The record gives both
hashes for each shot: the approved frame, and the copy of it inside the deck.

In the folder: the files asked for, the approved pictures and clips under their own paths
when the editor's files are there (so the edit list and shot list find them), delivery.json,
and SHA256SUMS.

What it does not say. It proves which source files went in. It does not say anyone has
looked at the finished deck or cut: crops, fonts and text are drawn when they are made.
It is a set of hashes, not a signature, so it shows a changed file, not who changed it.

Exit: 0 done, 2 asked wrongly, 3 not approved or the approval no longer holds, 5 a file
could not be made, written or verified, 6 the run changed while this was working.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export as exporter  # noqa: E402
from _shotkit import (  # noqa: E402
    Stop, find_frame, folder_ref, inside, iso_instant, load_json, own_file, own_folder, sha256_file,
)
from approve import _empty_shots, _latest_critiques, approve, delivery_errors, status  # noqa: E402

TARGETS = ("deck", "edit", "cut", "stills")
DEFAULT = ("deck", "edit")
MANIFEST, SUMS = "delivery.json", "SHA256SUMS"
SCOPE = "Source pictures and clips. Nobody is recorded as having looked at the finished files."
SHA = re.compile(r"[0-9a-f]{64}")


class Refused(Stop):
    """Stops with the exit code that says which kind of no it was."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------
# What was approved
# --------------------------------------------------------------------------

def standing_approval(out_dir: Path) -> dict:
    """The newest delivery approval, when it holds and the run passes its checks."""
    docs, errors = status(out_dir)
    if errors:
        raise Refused(3, "an approval file is not readable: " + "; ".join(errors))
    docs = [d for d in docs if d["what"] == "delivery"]
    if not docs:
        raise Refused(3, "nobody has approved this delivery. Look at every picture and watch every clip, then: "
                         f"sk approve {out_dir} --by \"Name\" --what delivery")
    newest = docs[-1]
    if not newest["holds"]:
        raise Refused(3, f"the approval by {newest['by']} no longer holds: {newest['why']}. "
                         "Look again, then approve the delivery again")
    broken = delivery_errors(out_dir)
    if broken:
        raise Refused(3, f"the run does not pass its checks: {broken[0].splitlines()[0]}. Run: sk validate {out_dir}")
    return newest


def chosen(out_dir: Path, approval: dict) -> dict[str, dict]:
    """{shot: {"frame": {path, sha256}, "clip": {path, sha256}}}, from what the approval names."""
    latest = _latest_critiques(out_dir)
    picked: dict[str, dict] = {}
    for shot in approval["frames"]:
        frame = find_frame(out_dir, shot)
        if frame is None:
            raise Refused(6, f"{shot}'s picture went away while this was working. Run it again")
        picked.setdefault(shot, {})["frame"] = {
            "path": frame.relative_to(out_dir).as_posix(), "sha256": latest[shot]["image_sha256"]}
    for shot, clip in approval["clips"].items():
        picked.setdefault(shot, {})["clip"] = {"path": Path(clip["path"]).as_posix(), "sha256": clip["sha256"]}
    return dict(sorted(picked.items()))


def copy_checked(out_dir: Path, rel: str, dest_root: Path, digest: str | None = None) -> str:
    """Copy one file of the run, and return the hash of the copy."""
    source, dest = out_dir / rel, dest_root / rel
    if not own_file(out_dir, source):
        raise Refused(6, f"{rel} went away while this was working. Run it again")
    # A path with `..` or through a link can be inside the run and still land outside the copy.
    if not inside(dest_root, dest):
        raise Refused(3, f"{rel} is a path that leaves the folder, so it is not used")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    copied = sha256_file(dest)
    if digest and copied != digest:
        raise Refused(6, f"{rel} changed while this was working. Look at it again before you ship")
    return copied


def make_stage(out_dir: Path, stage: Path, approval: dict, files: dict[str, dict]) -> dict[str, str]:
    """A run folder that holds the approved files and no other picture or clip. Returns what
    was copied, by hash."""
    taken: dict[str, str] = {}

    def take(rel: str, digest: str | None = None) -> None:
        taken[rel] = copy_checked(out_dir, rel, stage, digest)

    shots, _ = load_json(out_dir / "shots.json")
    shots = shots if isinstance(shots, dict) else {}
    take("shots.json", approval["shots_sha256"])
    lock = folder_ref(out_dir, shots.get("brand_lock_ref"), "brand-lock.snapshot.md")
    for rel, digest in (("text-overlays.json", approval.get("text_overlays_sha256")),
                        (lock[0], approval.get("brand_lock_sha256")),
                        ("media/media.json", approval.get("media_sha256"))):
        if digest:
            take(rel, digest)
    # The plan's own record, and the checks, which name the generator behind each picture.
    for rel in ("run.json", *(f["critique_ref"] for f in approval["frames"].values())):
        take(rel)
    for kinds in files.values():
        for entry in kinds.values():
            take(entry["path"], entry["sha256"])
    return taken


# --------------------------------------------------------------------------
# The finished folder
# --------------------------------------------------------------------------

MAX_DECK_BYTES = 4 << 30


def deck_pictures(deck: Path) -> set[str]:
    """The hash of every picture inside a deck. Read a piece at a time and up to a limit,
    because a small file from someone else can unpack to fill the computer."""
    found = set()
    with zipfile.ZipFile(deck) as zf:
        if any(i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for i in zf.infolist()):
            raise zipfile.BadZipFile("the deck is locked or packed in a way PowerPoint does not use")
        pictures = [i for i in zf.infolist() if i.filename.startswith("ppt/media/") and not i.is_dir()]
        if sum(i.file_size for i in pictures) > MAX_DECK_BYTES:
            raise zipfile.BadZipFile("the pictures in the deck are too large to check")
        for picture in pictures:
            digest = hashlib.sha256()
            with zf.open(picture) as fh:
                while block := fh.read(1 << 20):
                    digest.update(block)
            found.add(digest.hexdigest())
    return found


def made_in_full(report: dict, files: dict[str, dict], left_out: list[str]) -> None:
    """A draft may leave something out and say so. A delivery may not."""
    for kind in TARGETS:
        gone = [s for s in (report.get(kind) or {}).get("missing") or [] if s not in left_out]
        if gone and kind != "edit":  # the edit list names a clip-only shot by its clip
            raise Refused(5, f"the {kind} came out without {', '.join(gone)}, so nothing was delivered")
    if (report.get("deck") or {}).get("undrawn"):
        fix = ("ffmpeg could not read it. Save that picture as a PNG and check it again" if exporter.find_ffmpeg() else
               "putting one in a deck needs ffmpeg. Install it (on a Mac: brew install ffmpeg) and run this again")
        raise Refused(5, f"{', '.join(report['deck']['undrawn'])} is a WebP, and {fix}")
    if "cut" in report and not report["cut"]["text"]:
        raise Refused(5, "the cut came out without its on-screen text, which needs Chrome, Edge, Brave or Chromium. "
                         "Nothing was delivered")
    if "deck" in report:
        embedded = report["deck"]["embedded"]
        if set(embedded) != {s for s, kinds in files.items() if "frame" in kinds}:
            raise Refused(5, "the deck does not show every approved picture, so nothing was delivered")
        for shot, digest in embedded.items():
            files[shot]["frame"]["in_deck_sha256"] = digest


def source_hashes(files: dict) -> dict:
    """What was approved, without what the deck made of it."""
    return {shot: {kind: (e["path"], e["sha256"]) for kind, e in kinds.items()} for shot, kinds in files.items()}


def listing(folder: Path) -> list[dict]:
    return [{"path": p.relative_to(folder).as_posix(), "sha256": sha256_file(p), "bytes": p.stat().st_size}
            for p in sorted(folder.rglob("*")) if p.is_file()]


def written_by_the_computer(path: Path) -> bool:
    """Files Finder, Windows and some disks add to a folder nobody changed."""
    return path.name in (".DS_Store", "Thumbs.db", "desktop.ini") or path.name.startswith("._")


def verify(folder: Path) -> dict:
    """Check a delivery against its own record. Needs nothing but the folder."""
    def bad(why: str) -> Refused:
        return Refused(5, f"this delivery does not verify: {why}")

    if not folder.is_dir():
        raise Refused(2, f"no delivery folder at {folder}")
    doc, err = load_json(folder / MANIFEST)
    if err or not isinstance(doc, dict):
        raise bad(f"{MANIFEST} is missing or not readable")
    if doc.get("version") != 1:
        raise bad(f"{MANIFEST} is version {doc.get('version')}, and this tool reads version 1")
    entries, files = doc.get("files"), doc.get("sources")
    if not isinstance(entries, list) or not isinstance(files, dict):
        raise bad(f"{MANIFEST} does not list its files")
    approved = doc.get("approved")
    if not isinstance(approved, dict) or not all(isinstance(approved.get(k), str) for k in ("by", "at", "sha256")):
        raise bad(f"{MANIFEST} does not say who approved it")
    named: dict[str, str] = {}
    for entry in entries:
        rel, digest = (entry.get("path"), entry.get("sha256")) if isinstance(entry, dict) else (None, None)
        if (not isinstance(rel, str) or not isinstance(digest, str) or not SHA.fullmatch(digest) or "\\" in rel
                or PurePosixPath(rel).is_absolute() or ".." in PurePosixPath(rel).parts or rel in named):
            raise bad(f"{MANIFEST} has an entry that is not a file of this folder")
        named[rel] = digest
    try:
        sums = {line[66:]: line[:64] for line in (folder / SUMS).read_text(encoding="utf-8").splitlines() if line}
    except (OSError, UnicodeDecodeError):
        raise bad(f"{SUMS} is missing or not readable") from None
    if sums != {**named, MANIFEST: sha256_file(folder / MANIFEST)}:
        raise bad(f"{SUMS} and {MANIFEST} do not agree")
    here = set()
    for path in folder.rglob("*"):
        rel = path.relative_to(folder).as_posix()
        if path.is_symlink():
            raise bad(f"{rel} is a link, not a file")
        if path.is_file() and (rel in named or not written_by_the_computer(path)):
            here.add(rel)
    expected = set(named) | {MANIFEST, SUMS}
    if expected - here:
        raise bad(f"missing {', '.join(sorted(expected - here))}")
    if here - expected:
        raise bad(f"not part of the delivery: {', '.join(sorted(here - expected))}")
    changed = [rel for rel, digest in named.items() if sha256_file(folder / rel) != digest]
    if changed:
        raise bad(f"changed since it was made: {', '.join(changed)}")
    try:
        if "storyboard.pptx" in named and deck_pictures(folder / "storyboard.pptx") != {
                k["frame"]["in_deck_sha256"] for k in files.values() if "frame" in k}:
            raise bad("the pictures inside the deck are not the ones it was made with")
        for shot, kinds in files.items():
            for entry in kinds.values():
                if entry["path"] in named and named[entry["path"]] != entry["sha256"]:
                    raise bad(f"{shot}'s file is not the approved one")
    except (zipfile.BadZipFile, zlib.error, OSError, KeyError, TypeError, AttributeError):
        raise bad("the deck or the list of sources is not readable") from None
    return doc


def clear_abandoned(home: Path) -> None:
    """Remove half-made folders a day old, left by a run that was killed outright."""
    for old in home.glob(".making-*"):
        try:
            if old.is_dir() and not old.is_symlink() and time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(old, ignore_errors=True)
        except FileNotFoundError:
            pass  # another run cleared it first


def deliver(out_dir: Path, targets: list[str], check_only: bool = False, browser: str | None = "find",
            before_publish=None) -> tuple[Path | None, dict]:
    """Make the delivery, or return the one already made from the same approval."""
    out_dir = out_dir.resolve()
    if not (out_dir / "shots.json").is_file():
        raise Refused(2, f"no shots.json in {out_dir}")
    targets = [t for t in TARGETS if t in targets]
    approval = standing_approval(out_dir)
    signed = sha256_file(out_dir / approval["_ref"])
    files = chosen(out_dir, approval)
    only_clip = [s for s, kinds in files.items() if "frame" not in kinds]
    if only_clip and {"deck", "stills"} & set(targets):
        raise Refused(3, f"{', '.join(only_clip)} is a clip with no picture, so a deck or stills would leave it out. "
                         "Ask for edit or cut, or make a frame for it")
    plan, _ = load_json(out_dir / "shots.json")
    untimed = [s["id"] for s in plan["shots"] if s["id"] in files and not exporter.timed(s)]
    delivery_id = f"{signed[:12]}-{'-'.join(targets)}"
    doc = {
        "version": 1, "id": delivery_id, "run_id": approval["run_id"], "targets": targets, "scope": SCOPE,
        "approved": {"by": approval["by"], "at": approval["at"], "sha256": signed},
        "shots_sha256": approval["shots_sha256"], "sources": files, "left_out": _empty_shots(out_dir)[1],
        "not_in_cut": untimed,
    }
    if check_only:
        return None, doc

    package = None
    try:
        home = own_folder(out_dir, out_dir / "export")
        home.mkdir(exist_ok=True)
        home = own_folder(out_dir, home / "deliveries")
        home.mkdir(exist_ok=True)
        clear_abandoned(home)
    except OSError as err:
        raise Refused(5, f"cannot write in {out_dir / 'export'} ({err.strerror or err})") from None
    final = home / delivery_id
    if final.is_symlink() or final.exists():
        made = verify(final)
        if made.get("approved", {}).get("sha256") != signed or source_hashes(made["sources"]) != source_hashes(files):
            raise Refused(6, f"{final} holds another delivery. It was left as it is")
        return final, made

    try:
        package = Path(tempfile.mkdtemp(prefix=".making-", dir=home))
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp).resolve() / "run"
            stage.mkdir()
            taken = make_stage(out_dir, stage, approval, files)
            try:
                report = exporter.export(stage, targets, browser=browser, final=approval)
            except Stop as stop:
                raise Refused(5, str(stop)) from None
            made_in_full(report, files, doc["left_out"])
            for path in sorted((stage / "export").iterdir()):
                if path.suffix != ".zip":  # the zips repeat the folders
                    shutil.move(str(path), package / path.name)
            if "edit" in targets:
                for kinds in files.values():
                    for entry in kinds.values():
                        copy_checked(stage, entry["path"], package, entry["sha256"])
        doc["made_at"] = iso_instant()
        doc["files"] = listing(package)
        (package / MANIFEST).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        lines = [f"{f['sha256']}  {f['path']}" for f in [*doc["files"], {"path": MANIFEST, "sha256": sha256_file(package / MANIFEST)}]]
        (package / SUMS).write_text("\n".join(lines) + "\n", encoding="utf-8")
        verify(package)
        if before_publish:
            before_publish()
        # The run once more, so nothing that changed while the files were made is shipped as approved.
        try:
            now = standing_approval(out_dir)
        except Refused as stop:
            raise Refused(6, f"the run changed while this was working, so nothing was delivered. {stop}") from None
        if sha256_file(out_dir / now["_ref"]) != signed:
            raise Refused(6, "there is a newer approval than the one this started from. Run it again")
        moved = [rel for rel, digest in taken.items()
                 if not own_file(out_dir, out_dir / rel) or sha256_file(out_dir / rel) != digest]
        if moved:
            raise Refused(6, f"{', '.join(moved)} changed while this was working, so nothing was delivered. Run it again")
        package.chmod(0o755)
        try:
            os.rename(package, final)
        except OSError:
            if not final.exists():
                raise
            return final, verify(final)  # another run finished the same delivery first
        return final, doc
    except OSError as err:
        raise Refused(5, f"could not write the delivery ({err.strerror or err}). Nothing was delivered") from None
    finally:
        if package:
            shutil.rmtree(package, ignore_errors=True)


# --------------------------------------------------------------------------
# Selftest
# --------------------------------------------------------------------------

def selftest() -> int:
    from unittest import mock

    worked = Path(__file__).resolve().parent.parent / "skills" / "visual-asset-critic" / "examples" / "worked-run"
    checks: list[tuple[str, bool]] = []

    def tree(folder: Path) -> dict[str, str]:
        return {p.relative_to(folder).as_posix(): sha256_file(p) for p in sorted(folder.rglob("*"))
                if p.is_file() and p.relative_to(folder).parts[0] != "export"}

    def leftovers(run: Path) -> list[Path]:
        home = run / "export" / "deliveries"
        return list(home.iterdir()) if home.is_dir() else []

    def refuses(run: Path, code: int, words: str = "", **kw) -> bool:
        """It stops with this code, leaves the run as it was, and leaves no delivery behind."""
        before, had = tree(run), leftovers(run)
        try:
            deliver(run, list(DEFAULT), browser=None, **kw)
        except Refused as stop:
            return stop.code == code and words in str(stop) and tree(run) == before and leftovers(run) == had
        return False

    with tempfile.TemporaryDirectory() as tmp:
        count = 0

        def fresh(sign: bool = True) -> Path:
            nonlocal count
            count += 1
            run = Path(tmp) / f"run {count}"
            shutil.copytree(worked, run)
            (run / "clips" / "round-1").mkdir(parents=True)
            (run / "clips" / "round-1" / "shot_01.mp4").write_bytes(b"the approved clip")
            if sign:
                approve(run, "Dana Reyes", "delivery", "private note", at="2026-01-31T09:00:00Z")
            return run

        run = fresh()
        before = tree(run)
        _, could = deliver(run, list(DEFAULT), check_only=True)
        checks.append(("--check writes nothing", not (run / "export").exists() and could["targets"] == ["deck", "edit"]))
        final, doc = deliver(run, list(DEFAULT), browser=None)
        frames = {sha256_file(run / "frames/round-1/shot_01.png"), sha256_file(run / "frames/round-2/shot_02.png")}
        checks.append(("the deck holds the approved pictures and no other", deck_pictures(final / "storyboard.pptx") == frames))
        with mock.patch.object(exporter, "sha256_file", return_value="0" * 64):
            checks.append(("a deck that does not match its own list is not delivered", refuses(fresh(), 5, "inside the deck")))
        full = {"cut": {"missing": [], "text": False}}
        for label, report in (("a cut without its on-screen text", full), ("a deck with a WebP it could not show", {
                "deck": {"missing": [], "undrawn": ["shot_01"], "embedded": {}}}), ("stills with a shot missing", {
                "stills": {"missing": ["shot_02"]}})):
            try:
                made_in_full(report, {}, [])
                checks.append((f"{label} is not delivered", False))
            except Refused as stop:
                checks.append((f"{label} is not delivered", stop.code == 5))
        checks.append(("the run folder is not changed", tree(run) == before))
        edl = (final / "edit" / "cut.edl").read_text()
        checks.append(("the approved clip and pictures travel with the edit list that names them",
                       (final / "clips/round-1/shot_01.mp4").read_bytes() == b"the approved clip" and "shot_01.mp4" in edl
                       and (final / "frames/round-2/shot_02.png").is_file() and not (final / "frames/round-1/shot_02.png").exists()))
        notes = [str(i["note"]) for c in run.glob("critiques/*/*.json") for i in json.loads(c.read_text()).get("issues") or []]
        with zipfile.ZipFile(final / "storyboard.pptx") as zf:
            words = "".join(zf.read(n).decode() for n in zf.namelist() if n.endswith(".xml"))
        checks.append(("the deck carries none of the critic's notes", bool(notes) and "Critic" not in words
                       and not any(escape(" ".join(n.split()))[:40] in words for n in notes)))
        checks.append(("the shot list calls a finished frame made, not still to make",
                       "To generate" not in (final / "edit/shot-list.csv").read_text()))
        text = (final / MANIFEST).read_text()
        checks.append(("the record holds no note and no path of this computer", "private note" not in text and tmp not in text))
        stamp = tree(final)
        checks.append(("asked again, it checks the one it made and points to it",
                       deliver(run, list(DEFAULT), browser=None)[0] == final and tree(final) == stamp))
        away = Path(tmp) / "somewhere else"
        shutil.copytree(final, away)
        (away / ".DS_Store").write_bytes(b"finder")
        (away / "edit" / "Thumbs.db").write_bytes(b"windows")
        (away / "._storyboard.pptx").write_bytes(b"a usb stick")
        checks.append(("a copy verifies on its own, after other computers have opened it", verify(away)["id"] == doc["id"]))

        def broken(change) -> bool:
            shutil.rmtree(away)
            shutil.copytree(final, away)
            change(away)
            try:
                verify(away)
                return False
            except Refused as stop:
                return stop.code == 5

        def resum(folder: Path, record: dict) -> None:
            (folder / MANIFEST).write_text(json.dumps(record))
            (folder / SUMS).write_text("".join(f"{sha256_file(folder / n)}  {n}\n" for n in [e["path"] for e in record["files"]] + [MANIFEST]))

        def unsigned(folder: Path) -> None:
            record = json.loads((folder / MANIFEST).read_text())
            del record["approved"]
            resum(folder, record)

        def swap_all(folder: Path) -> None:
            """A deck with another picture, and every hash in the record brought into line."""
            deck = folder / "storyboard.pptx"
            with zipfile.ZipFile(deck) as zf:
                parts = {n: zf.read(n) for n in zf.namelist()}
            with zipfile.ZipFile(deck, "w") as zf:
                for name, data in parts.items():
                    zf.writestr(name, data + b"x" if name.startswith("ppt/media/") else data)
            record = json.loads((folder / MANIFEST).read_text())
            for entry in record["files"]:
                entry["sha256"] = sha256_file(folder / entry["path"])
            resum(folder, record)

        for label, change in (
            ("a changed file", lambda d: (d / "edit" / "cut.edl").write_text("x")),
            ("a missing file", lambda d: (d / "storyboard.pptx").unlink()),
            ("an added file", lambda d: (d / "extra.png").write_bytes(b"x")),
            ("a record that is not text", lambda d: (d / MANIFEST).write_bytes(b"\xff\xfe" + text.encode())),
            ("a record that names nobody", unsigned),
            ("a changed record", lambda d: (d / MANIFEST).write_text(text.replace("Dana", "Dale"))),
            ("a deck with another picture in it", swap_all),
        ):
            checks.append((f"a delivery with {label} does not verify", broken(change)))

        # Text repeated many times packs to almost nothing. The limit goes by the size it unpacks to.
        global MAX_DECK_BYTES
        limit, MAX_DECK_BYTES = MAX_DECK_BYTES, 1000
        packed = Path(tmp) / "packed.pptx"
        with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("ppt/media/image1.png", b"0" * 100_000)
        try:
            deck_pictures(packed)
            stopped = False
        except zipfile.BadZipFile:
            stopped = True
        MAX_DECK_BYTES = limit
        checks.append(("a small deck that unpacks past the limit is not unpacked", stopped and len(deck_pictures(packed)) == 1))
        with zipfile.ZipFile(packed, "w", zipfile.ZIP_BZIP2) as zf:
            zf.writestr("ppt/media/image1.png", b"0")
        try:
            deck_pictures(packed)
            stopped = False
        except zipfile.BadZipFile:
            stopped = True
        checks.append(("a deck packed in a way PowerPoint does not use is refused, not a crash", stopped))

        checks.append(("without an approval of the delivery it refuses", refuses(fresh(sign=False), 3, "nobody has approved")))
        run = fresh(sign=False)
        approve(run, "Dana Reyes", "frames", None)
        checks.append(("an approval of the frames is not an approval of the delivery", refuses(run, 3)))

        def after(change) -> Path:
            run = fresh()
            change(run)
            return run

        def newer_frame(run: Path) -> None:
            (run / "frames/round-3").mkdir()
            shutil.copy(run / "frames/round-1/shot_01.png", run / "frames/round-3/shot_02.png")

        def newer_clip(run: Path) -> None:
            (run / "clips/round-2").mkdir()
            (run / "clips/round-2/shot_01.mp4").write_bytes(b"another take")

        for label, change, words in (
            ("a newer frame nobody checked", newer_frame, "shot_02"),
            ("a newer clip nobody approved", newer_clip, "shot_01's clip"),
            ("a clip with other bytes", lambda r: (r / "clips/round-1/shot_01.mp4").write_bytes(b"x"), "shot_01's clip"),
            ("a clip added for another shot", lambda r: (r / "clips/round-1/shot_02.mp4").write_bytes(b"x"), "shot_02's clip"),
            ("a second clip beside the approved one", lambda r: (r / "clips/round-1/shot_01.mov").write_bytes(b"x"), "shot_01.mov"),
            ("a list of media that came later", lambda r: ((r / "media").mkdir(), (r / "media/media.json").write_text("{}")), "own media"),
            ("a clip taken away", lambda r: (r / "clips/round-1/shot_01.mp4").unlink(), "shot_01's clip"),
            ("a reviewed picture with other bytes", lambda r: (r / "frames/round-2/shot_02.png").write_bytes(b"x"), "shot_02"),
            ("a changed on-screen text", lambda r: (r / "text-overlays.json").write_text((r / "text-overlays.json").read_text() + "\n"), "on-screen text"),
            ("no run.json", lambda r: (r / "run.json").unlink(), ""),
        ):
            checks.append((f"it refuses {label}", refuses(after(change), 3, words)))

        run = fresh()
        checks.append(("a change while it works stops it, and nothing is delivered", _changes_midway(run, leftovers)))
        run = fresh()
        checks.append(("so does a change to a file the approval does not name",
                       _changes_midway(run, leftovers, "run.json", lambda p: p.write_text(p.read_text() + "\n"))))
        run = fresh()
        (run / "frames/round-1/shot_02.png").unlink()
        checks.append(("a picture from an old round may be gone", deliver(run, ["edit"], browser=None)[0].is_dir()))
        run = fresh()
        old, new = (run / "export/deliveries" / f".making-{n}" for n in ("old", "new"))
        for folder in (old, new):
            folder.mkdir(parents=True)
        os.utime(old, (0, 0))
        deliver(run, ["edit"], browser=None)
        checks.append(("a folder left by a run that was killed is cleared, and one in use is not", not old.exists() and new.exists()))
        # A check may name its picture by any path that ends in the same bytes. None of them is copied.
        for label, ref in (("through a link and back out", "ln/../../frames/round-2/shot_02.png"), ("by its full path", None)):
            run = fresh(sign=False)
            (run / "ln").symlink_to(run / "frames/round-1", target_is_directory=True)
            path = run / "critiques/round-2/shot_02.critique.json"
            check = json.loads(path.read_text())
            check["image_ref"] = ref or str(run.resolve() / "frames/round-2/shot_02.png")
            path.write_text(json.dumps(check))
            approve(run, "Dana Reyes", "delivery", None)
            around = sorted(p.name for p in run.parent.iterdir())
            made = deliver(run, list(DEFAULT), browser=None)[0]
            with zipfile.ZipFile(made / "storyboard.pptx") as zf:
                cover = zf.read("ppt/slides/slide1.xml").decode()
            checks.append((f"a check that names its picture {label} is delivered, and its cover says who approved",
                           "Dana Reyes" in cover and sorted(p.name for p in run.parent.iterdir()) == around))
        box = run.parent / "box" / "stage"
        box.mkdir(parents=True)
        try:
            copy_checked(run, "ln/../../frames/round-2/shot_02.png", box)
            escaped = True
        except Refused:
            escaped = False
        checks.append(("a copy that would land outside the working folder is refused, and nothing is written",
                       not escaped and [p.name for p in box.parent.iterdir()] == ["stage"] and not any(box.iterdir())))
        shutil.rmtree(box.parent)

        run = fresh()  # made before the disk fills up
        with mock.patch.object(shutil, "copyfile", side_effect=OSError(28, "No space left on device")):
            checks.append(("a full disk leaves no half delivery", refuses(run, 5, "No space left")))

        run = fresh(sign=False)
        plan = json.loads((run / "shots.json").read_text())
        for path in [*run.glob("frames/round-*/shot_02.png"), *run.glob("critiques/round-*/shot_02.critique.json")]:
            path.unlink()
        try:
            approve(run, "Dana Reyes", "delivery", None)
            needs = ""
        except Stop as stop:
            needs = str(stop)
        checks.append(("a delivery is not approved while a shot has no picture and no clip", "shot_02" in needs))
        (run / "clips/round-1/shot_02.mp4").write_bytes(b"clip only")
        approve(run, "Dana Reyes", "delivery", None)
        old_check = run / "critiques/round-2/shot_02.critique.json"
        old_check.write_bytes((worked / "critiques/round-2/shot_02.critique.json").read_bytes())
        approve(run, "Dana Reyes", "delivery", None, at="2027-01-31T09:00:00Z")
        checks.append(("the old check of a frame that is gone does not block it", status(run)[0][-1]["holds"]))
        checks.append(("a deck that would call a clip-only shot still to make is refused", refuses(run, 3, "shot_02")))
        only, made = deliver(run, ["edit"], browser=None)
        checks.append(("a shot that is only a clip is approved and shipped as a clip",
                       set(made["sources"]["shot_02"]) == {"clip"} and (only / "clips/round-1/shot_02.mp4").is_file()
                       and len(plan["shots"]) == 2))

    ok = True
    for label, passed in checks:
        print(f"  {'ok  ' if passed else 'FAIL'}  selftest: {label}")
        ok = ok and passed
    print()
    print("Selftest passed." if ok else "Selftest FAILED.")
    return 0 if ok else 1


def _changes_midway(run: Path, leftovers, rel: str = "clips/round-1/shot_01.mp4",
                    change=lambda path: path.write_bytes(b"swapped")) -> bool:
    try:
        deliver(run, list(DEFAULT), browser=None, before_publish=lambda: change(run / rel))
    except Refused as stop:
        return stop.code == 6 and not leftovers(run)
    return False


def main() -> int:
    p = argparse.ArgumentParser(description="Ship exactly the pictures and clips a person approved.")
    p.add_argument("folder", nargs="?", type=Path, help="The run folder, or with --verify a delivery folder")
    p.add_argument("what", nargs="*", help=f"{', '.join(TARGETS)}. Default: {' and '.join(DEFAULT)}")
    p.add_argument("--check", action="store_true", help="Say whether it could ship, and write nothing")
    p.add_argument("--verify", action="store_true", help="Check a finished delivery against its own record")
    p.add_argument("--selftest", action="store_true", help="Prove the tool's guarantees")
    args = p.parse_args()
    if args.selftest:
        return selftest()
    if not args.folder:
        p.print_usage()
        return 2
    # Closing the terminal or stopping the process clears the half-made folder, as Ctrl-C does.
    for name in ("SIGTERM", "SIGHUP"):
        number = getattr(signal, name, None)
        if number is not None and signal.getsignal(number) == signal.SIG_DFL:
            signal.signal(number, lambda n, _: sys.exit(128 + n))
    try:
        if args.verify:
            if args.what or args.check:
                raise Refused(2, "--verify takes one delivery folder and nothing else")
            doc = verify(args.folder)
            print(f"Verified: {len(doc['files'])} files, unchanged. Source files approved by "
                  f"{doc['approved']['by']}, {doc['approved']['at']}.")
            extra = sorted(p.relative_to(args.folder).as_posix() for p in args.folder.rglob("*") if written_by_the_computer(p))
            if extra:
                print(f"  Also here, and not part of the delivery: {', '.join(extra)}. Computers add these on their own.")
            return 0
        unknown = [w for w in args.what if w not in TARGETS]
        if unknown:
            raise Refused(2, f"'{unknown[0]}' is not something to deliver. Use: {', '.join(TARGETS)}")
        final, doc = deliver(args.folder, args.what or list(DEFAULT), args.check)
    except Stop as stop:
        print(f"shotkit: {stop}", file=sys.stderr)
        return getattr(stop, "code", 5)
    except OSError as err:
        print(f"shotkit: cannot read or write {err.filename or 'a file'} ({err.strerror or err})", file=sys.stderr)
        return 5
    if final is None:
        print(f"Ready to ship: {', '.join(doc['targets'])}. Approved by {doc['approved']['by']}. Nothing was written.")
    else:
        print(f"Delivered to {final}")
    for shot, kinds in doc["sources"].items():
        print(f"  {shot}  " + ", ".join(e["path"] for e in kinds.values()))
    if doc["left_out"]:
        print(f"  left out, optional and empty: {', '.join(doc['left_out'])}")
    if doc["not_in_cut"] and {"cut", "edit"} & set(doc["targets"]):
        print(f"  no time in the plan, so not in the cut or the edit list: {', '.join(doc['not_in_cut'])}")
    print("  These source files are the approved ones. Open the finished files yourself before you send them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
