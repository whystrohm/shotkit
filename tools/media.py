#!/usr/bin/env python3
"""
Start a storyboard from photos and clips you already have.

    sk media scan  ~/Desktop/shoot --out output/     list every photo and clip, make thumbnails
    sk media list  output/                           what was found, what Claude saw, where it went
    sk media place output/                           put each file on the shot the plan gave it
    sk media --selftest

`scan` never changes or moves your files. It writes output/media/media.json and small
thumbnails under output/media/thumbs/, which is what Claude looks at, one by one, before
it plans a shot. A clip gets three thumbnails: its first, middle and last frame.

`place` reads shots.json. A shot whose "source" says {"type": "own", "media": "m03"}
gets that file copied to frames/round-1/ (a photo) or clips/round-1/ (a clip, with its
first frame as the shot's frame and its last frame kept for the shot that follows).
A shot whose source says {"type": "generate"} is a gap, and is left for `sk generate`.

Standard library only. ffmpeg and ffprobe are used when they are installed: they are
what reads a clip. Without them photos still work, and clips are listed by name and
size only.
"""

from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _shotkit import (  # noqa: E402
    IMAGE_EXTS, SHOT_ID_RE, Stop, files_named, inside, iso_instant, links_work, load_json, own_file, own_folder, own_place,
    sha256_file,
)

PHOTO_EXTS = IMAGE_EXTS + ("heic", "heif", "tif", "tiff")
CLIP_EXTS = ("mp4", "mov", "m4v", "webm")
# What a browser can show without converting.
WEB_PHOTO = IMAGE_EXTS
WEB_CLIP = ("mp4", "mov", "m4v", "webm")
THUMB_EDGE = 1024
MEDIA_DIR = "media"
INBOX = "inbox"


def have(tool: str) -> str | None:
    return shutil.which(tool)


def run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


# --------------------------------------------------------------------------
# reading a file
# --------------------------------------------------------------------------
def image_size(path: Path) -> tuple[int, int] | None:
    """Width and height of a PNG, JPEG or WebP from its header. None if unreadable."""
    try:
        with path.open("rb") as fh:
            head = fh.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                return struct.unpack(">II", head[16:24])
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                chunk = head[12:16]
                if chunk == b"VP8X":
                    w = int.from_bytes(head[24:27], "little") + 1
                    h = int.from_bytes(head[27:30], "little") + 1
                    return (w, h)
                if chunk == b"VP8 ":
                    w, h = struct.unpack("<HH", head[26:30])
                    return (w & 0x3FFF, h & 0x3FFF)
                if chunk == b"VP8L":
                    bits = int.from_bytes(head[21:25], "little")
                    return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
                return None
            if head[:2] == b"\xff\xd8":
                fh.seek(2)
                while True:
                    marker = fh.read(4)
                    if len(marker) < 4 or marker[0] != 0xFF:
                        return None
                    kind, length = marker[1], struct.unpack(">H", marker[2:4])[0]
                    if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
                        data = fh.read(5)
                        h, w = struct.unpack(">HH", data[1:5])
                        return (w, h)
                    fh.seek(length - 2, 1)
    except (OSError, struct.error):
        return None
    return None


# The formats a photo or a clip can have, for ffmpeg. It knows many more, and some of those
# are only a list of other files or addresses to open.
FORMATS = "mov,matroska,image2,png_pipe,jpeg_pipe,webp_pipe,webp,tiff_pipe"


def media_input(path: Path) -> list[str]:
    """How ffmpeg and ffprobe are given a photo or a clip: held to those formats, and by its
    full path, so a file in a folder named `http:` is never read as an address.

    ffmpeg reads a picture's path with `%01d` in it as a numbered series and opens a file in
    some other folder. Where there is a percent sign it is told to take the name as it is."""
    full = path.resolve()
    as_named = ["-f", "image2", "-pattern_type", "none"] if "%" in str(full) and kind_of(full) == "photo" else []
    return ["-format_whitelist", FORMATS, *as_named, "-i", str(full)]


def probe(path: Path, kind: str) -> dict:
    """Size, and for a clip its length and frame rate. Missing values stay None."""
    info: dict = {"width": None, "height": None, "duration_s": None, "fps": None}
    if have("ffprobe") and is_media(path):
        out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                   "stream=width,height,r_frame_rate,duration:stream_side_data=rotation:format=duration",
                   "-of", "json", *media_input(path)])
        try:
            doc = json.loads(out.stdout or b"{}")
            stream = (doc.get("streams") or [{}])[0]
            w, h = stream.get("width"), stream.get("height")
            rotation = next((abs(int(float(s["rotation"]))) for s in stream.get("side_data_list") or []
                             if "rotation" in s), 0)
            if rotation in (90, 270) and w and h:
                w, h = h, w
            info["width"], info["height"] = w, h
            if kind == "clip":
                length = stream.get("duration") or (doc.get("format") or {}).get("duration")
                info["duration_s"] = round(float(length), 2) if length else None
                num, _, den = (stream.get("r_frame_rate") or "").partition("/")
                if num and den and float(den):
                    info["fps"] = round(float(num) / float(den), 2)
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    if kind == "photo" and not info["width"]:
        size = image_size(path)
        if size:
            info["width"], info["height"] = size
    return info


def aspect_name(w: int | None, h: int | None) -> str | None:
    if not w or not h:
        return None
    ratio = w / h
    named = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0, "4:5": 0.8, "4:3": 4 / 3, "3:4": 0.75, "3:2": 1.5, "2:3": 2 / 3}
    best = min(named, key=lambda k: abs(named[k] - ratio))
    return best if abs(named[best] - ratio) < 0.04 else f"{ratio:.2f}:1"


def still(src: Path, dest: Path, at: float | None = None, edge: int | None = THUMB_EDGE) -> bool:
    """One JPEG from a photo or from a moment in a clip. False if nothing here can make it."""
    if not is_media(src):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    if have("ffmpeg"):
        cmd = ["ffmpeg", "-v", "error", "-y"]
        if at is not None:
            cmd += ["-ss", f"{max(at, 0):.2f}"]
        cmd += [*media_input(src), "-frames:v", "1"]
        if edge:
            cmd += ["-vf", f"scale='min({edge},iw)':'min({edge},ih)':force_original_aspect_ratio=decrease"]
        cmd += ["-q:v", "3", "-update", "1", str(dest)]  # -update: write to this name, whatever is in it
        if run(cmd).returncode == 0 and dest.exists() and dest.stat().st_size:
            return True
    if at is None and have("sips"):
        cmd = ["sips", "-s", "format", "jpeg"]
        if edge:
            cmd += ["-Z", str(edge)]
        cmd += [str(src.resolve()), "--out", str(dest)]
        if run(cmd).returncode == 0 and dest.exists() and dest.stat().st_size:
            return True
    return False


# --------------------------------------------------------------------------
# scan
# --------------------------------------------------------------------------
def kind_of(path: Path) -> str | None:
    ext = path.suffix.lstrip(".").lower()
    return "photo" if ext in PHOTO_EXTS else "clip" if ext in CLIP_EXTS else None


def is_media(path: Path) -> bool:
    """
    Whether a file really is a photo or a clip: by the name it has once links are
    followed, and by its first bytes. A list can call any file a photo, and a link can
    give any file a photo's name, so neither is taken on trust before a copy.
    """
    try:
        real = path.resolve()
        if kind_of(path) is None or kind_of(real) is None:
            return False
        with real.open("rb") as handle:
            head = handle.read(16)
        # A movie file starts with a part that gives its own length. Text that only has the
        # right letters in the right place gives a length no such file has.
        length = int.from_bytes(head[:4], "big")
        fits = length in (0, 1) or 8 <= length <= real.stat().st_size
    except (OSError, ValueError, RuntimeError):
        return False
    return (
        head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff")           # PNG, JPEG
        or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")                                  # WebP
        or head[:4] in (b"II*\x00", b"MM\x00*")                                            # TIFF
        or (fits and head[4:8] == b"ftyp")                                                  # HEIC, MP4, MOV, M4V
        or (fits and head[4:8] in (b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot", b"uuid", b"styp"))  # other MOV and MP4
        or head[:4] == b"\x1a\x45\xdf\xa3"                                                 # WebM
    )


def load_media(out_dir: Path) -> dict:
    path = out_dir / MEDIA_DIR / "media.json"
    if not own_file(out_dir, path):
        return {"version": 1, "sources": [], "items": []}
    doc, err = load_json(path)
    if err or not isinstance(doc, dict):
        return {"version": 1, "sources": [], "items": []}
    doc.setdefault("items", [])
    doc.setdefault("sources", [])
    return doc


def save_media(out_dir: Path, doc: dict) -> None:
    path = own_place(out_dir, out_dir / MEDIA_DIR / "media.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def scan(folder: Path, out_dir: Path) -> tuple[dict, list[dict]]:
    """
    Add every photo and clip under folder to media.json. Returns (doc, new items).

    A file already listed (same bytes) keeps its id, its note and its placement, so
    scanning again after adding files only adds the new ones.
    """
    folder = folder.resolve()
    if not folder.is_dir():
        raise Stop(f"{folder} is not a folder")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_resolved = out_dir.resolve()
    thumbs = own_folder(out_dir, out_dir / MEDIA_DIR / "thumbs")
    doc = load_media(out_dir)
    by_hash = {item["sha256"]: item for item in doc["items"]}
    if str(folder) not in doc["sources"]:
        doc["sources"].append(str(folder))
    used = {int(item["id"][1:]) for item in doc["items"] if item["id"][1:].isdigit()}
    next_id = max(used | {0}) + 1
    new: list[dict] = []
    files = sorted(p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".") and kind_of(p))
    for path in files:
        resolved = path.resolve()
        # Never list the thumbnails, or the frames and clips already placed on shots.
        if out_resolved in resolved.parents and resolved.parent != (out_resolved / MEDIA_DIR / INBOX):
            continue
        digest = sha256_file(path)
        if digest in by_hash:
            by_hash[digest]["file"] = str(resolved)
            continue
        kind = kind_of(path)
        info = probe(path, kind)
        item = {
            "id": f"m{next_id:02d}", "file": str(resolved), "name": path.name, "kind": kind,
            "bytes": path.stat().st_size, "sha256": digest, **info,
            "aspect": aspect_name(info["width"], info["height"]),
            "thumbs": [], "note": None, "shots": [],
        }
        next_id += 1
        if kind == "photo":
            if still(path, own_place(out_dir, thumbs / f"{item['id']}.jpg")):
                item["thumbs"] = [f"{MEDIA_DIR}/thumbs/{item['id']}.jpg"]
        else:
            length = info["duration_s"] or 0
            moments = [("a", 0.0), ("b", length / 2), ("c", max(length - 0.15, 0))] if length else [("a", 0.0)]
            for tag, at in moments:
                if still(path, own_place(out_dir, thumbs / f"{item['id']}_{tag}.jpg"), at=at):
                    item["thumbs"].append(f"{MEDIA_DIR}/thumbs/{item['id']}_{tag}.jpg")
        doc["items"].append(item)
        by_hash[digest] = item
        new.append(item)
    doc["scanned_at"] = iso_instant()
    save_media(out_dir, doc)
    return (doc, new)


def describe(item: dict) -> str:
    size = f"{item['width']}x{item['height']}" if item.get("width") else "size unknown"
    length = f", {item['duration_s']}s" if item.get("duration_s") else ""
    where = ", ".join(item.get("shots") or []) or "not placed"
    return f"{item['id']}  {item['kind']:5}  {size}{length}  {item.get('aspect') or ''}  {item['name']}  -> {where}"


# --------------------------------------------------------------------------
# place
# --------------------------------------------------------------------------
def place(out_dir: Path, replace: bool = False) -> tuple[list[str], list[str]]:
    """
    Copy each shot's own photo or clip to where the board and the checks look.

    Returns (done, problems). A frame the critic has reviewed is never replaced.
    """
    shots_doc, err = load_json(out_dir / "shots.json")
    if err or not isinstance(shots_doc, dict):
        raise Stop(err or "shots.json is not readable")
    own_folder(out_dir, out_dir / MEDIA_DIR / "ends")
    doc = load_media(out_dir)
    items = {item["id"]: item for item in doc["items"]}
    for item in doc["items"]:
        item["shots"] = []
    done: list[str] = []
    problems: list[str] = []
    for shot in shots_doc.get("shots") or []:
        shot_id, source = shot.get("id"), shot.get("source")
        if not isinstance(shot_id, str) or not SHOT_ID_RE.match(shot_id) or not isinstance(source, dict):
            continue
        if source.get("type") != "own":
            continue
        item = items.get(source.get("media"))
        if item is None:
            problems.append(f"{shot_id}: media '{source.get('media')}' is not in media.json")
            continue
        src = Path(str(item.get("file") or "")).resolve()
        if not src.is_file():
            problems.append(f"{shot_id}: {src} is gone. Scan the folder again.")
            continue
        # media.json can come with a folder from someone else, and it names files anywhere
        # on this computer. Only a photo or a clip is ever copied into the run, whatever
        # the list calls it.
        if item.get("kind") not in ("photo", "clip") or not is_media(src):
            problems.append(f"{shot_id}: {src.name} is not a photo or a clip, so it was not copied")
            continue
        if not inside(out_dir, out_dir / "frames" / "round-1" / "x") or not inside(out_dir, out_dir / "clips" / "round-1" / "x"):
            problems.append(f"{shot_id}: frames/round-1 or clips/round-1 is a link out of this folder, so nothing was copied there")
            continue
        item["shots"].append(shot_id)
        frames = out_dir / "frames" / "round-1"
        reviewed = (out_dir / "critiques" / "round-1" / f"{shot_id}.critique.json").exists()
        have_frame = next(iter(files_named(frames, shot_id, IMAGE_EXTS)), None)
        ext = src.suffix.lstrip(".").lower()
        if item["kind"] == "photo":
            if have_frame and (reviewed or not replace):
                done.append(f"{shot_id}: keeps {have_frame.relative_to(out_dir)}")
                continue
            frames.mkdir(parents=True, exist_ok=True)
            if have_frame:
                have_frame.unlink()
            if ext in WEB_PHOTO:
                dest = own_place(out_dir, frames / f"{shot_id}.{'jpg' if ext == 'jpeg' else ext}")
                shutil.copyfile(src, dest)
            else:
                dest = own_place(out_dir, frames / f"{shot_id}.jpg")
                if not still(src, dest, edge=None):
                    problems.append(f"{shot_id}: {src.name} needs converting to JPEG, and neither ffmpeg nor sips is here")
                    continue
            done.append(f"{shot_id}: {item['id']} {src.name} -> {dest.relative_to(out_dir)}")
            continue
        # a clip
        clips = out_dir / "clips" / "round-1"
        clips.mkdir(parents=True, exist_ok=True)
        dest = clips / f"{shot_id}.{ext}"
        old = files_named(clips, shot_id, CLIP_EXTS)
        if old and not replace:
            done.append(f"{shot_id}: keeps {old[0].relative_to(out_dir)}")
        else:
            for path in old:
                path.unlink()
            shutil.copyfile(src, own_place(out_dir, dest))
            done.append(f"{shot_id}: {item['id']} {src.name} -> {dest.relative_to(out_dir)}")
        start = float(source.get("in") or 0)
        length = item.get("duration_s") or 0
        end = float(source.get("out") or length or 0)
        if not have_frame or (replace and not reviewed):
            frames.mkdir(parents=True, exist_ok=True)
            if have_frame:
                have_frame.unlink()
            if not still(src, own_place(out_dir, frames / f"{shot_id}.jpg"), at=start, edge=None):
                problems.append(f"{shot_id}: no ffmpeg here, so the clip has no still for the board or the check")
        if end:
            still(src, own_place(out_dir, out_dir / MEDIA_DIR / "ends" / f"{shot_id}.jpg"), at=max(end - 0.15, 0), edge=None)
    save_media(out_dir, doc)
    return (done, problems)


# --------------------------------------------------------------------------
# the board's upload
# --------------------------------------------------------------------------
def safe_name(name: str) -> str | None:
    """A bare file name with a known extension, or None."""
    name = Path(name.replace("\\", "/")).name.strip()
    cleaned = "".join(c if c.isalnum() or c in "._- " else "_" for c in name).strip(" .")
    if not cleaned or kind_of(Path(cleaned)) is None:
        return None
    return cleaned[:120]


def inbox_path(out_dir: Path, name: str) -> Path | None:
    """A free place in media/inbox/ for a dropped file, or None when it is no photo or clip."""
    cleaned = safe_name(name)
    if cleaned is None:
        return None
    inbox = own_folder(out_dir, out_dir / MEDIA_DIR / INBOX)
    inbox.mkdir(parents=True, exist_ok=True)
    dest = inbox / cleaned
    stem, suffix, n = dest.stem, dest.suffix, 2
    while dest.exists() or dest.is_symlink():  # a link to nothing is a name that is taken
        dest = inbox / f"{stem}-{n}{suffix}"
        n += 1
    return dest


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------
def tiny_png(path: Path, w: int, h: int, rgb: tuple[int, int, int]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def selftest() -> int:
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        shoot, out = root / "shoot", root / "output"
        (shoot / "day one").mkdir(parents=True)
        tiny_png(shoot / "wide.png", 160, 90, (40, 80, 120))
        tiny_png(shoot / "day one" / "tall.png", 90, 160, (120, 80, 40))
        (shoot / "notes.txt").write_text("not media")
        (shoot / ".hidden.png").write_bytes(b"x")
        clip = None
        if have("ffmpeg") and have("ffprobe"):
            clip = shoot / "pan.mp4"
            made = run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=2",
                        "-pix_fmt", "yuv420p", str(clip)])
            if made.returncode != 0 or not clip.exists():
                clip = None

        doc, new = scan(shoot, out)
        expected = 3 if clip else 2
        checks.append(("scan lists photos and clips and nothing else", len(new) == expected))
        by_name = {i["name"]: i for i in doc["items"]}
        checks.append(("a photo's size is read", (by_name["wide.png"]["width"], by_name["wide.png"]["height"]) == (160, 90)))
        checks.append(("its shape is named", by_name["wide.png"]["aspect"] == "16:9" and by_name["tall.png"]["aspect"] == "9:16"))
        if have("ffmpeg") or have("sips"):
            checks.append(("a photo gets a thumbnail", bool(by_name["wide.png"]["thumbs"])
                           and (out / by_name["wide.png"]["thumbs"][0]).exists()))
        if clip:
            item = by_name["pan.mp4"]
            checks.append(("a clip's length is read", item["duration_s"] is not None and 1.8 <= item["duration_s"] <= 2.2))
            checks.append(("a clip gets its first, middle and last frame", len(item["thumbs"]) == 3))
            # A list of other files to open, under a clip's name.
            fake = Path(tmp) / "fake.mp4"
            fake.write_bytes(b"ffconcat version 1.0\nfile 'pan.mp4'\n")
            shutil.copy(shoot / "pan.mp4", Path(tmp) / "pan.mp4")
            checks.append(("a file that only calls itself a clip is never opened",
                           probe(fake, "clip")["width"] is None and probe(Path(tmp) / "pan.mp4", "clip")["width"] == 160
                           and not still(fake, Path(tmp) / "fake.jpg", 0.0)))
            for start in ("<!--free-->", "<!--ftyp-->", "<!--mdat-->", " <aaftyp:MPD "):
                fake.write_text(start + '<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"/>')
                checks.append((f"a list of clips that starts {start.strip()} is not a clip", not is_media(fake)))
            # ffmpeg reads and writes `run%01d` as run1, run2 and so on.
            counted, beside = Path(tmp) / "run%01d", Path(tmp) / "run1"
            counted.mkdir()
            beside.mkdir()
            tiny_png(counted / "a.png", 64, 32, (0, 0, 255))
            tiny_png(beside / "a.png", 160, 90, (255, 0, 0))
            (beside / "t.jpg").write_text("not to be touched")
            made = still(counted / "a.png", counted / "t.jpg")
            checks.append(("a percent sign in a folder's name does not lead to the folder beside it",
                           made and image_size(counted / "t.jpg") == (64, 32) and probe(counted / "a.png", "photo")["width"] == 64
                           and (beside / "t.jpg").read_text() == "not to be touched"))
            given = media_input(Path("http:/127.0.0.1/x.mp4"))
            checks.append(("a file is given to ffmpeg by its full path, held to photo and clip formats",
                           Path(given[-1]).is_absolute() and given[0] == "-format_whitelist" and "concat" not in given[1]))

        # a note and a second scan
        by_name["wide.png"]["note"] = "a wide of the shop front"
        save_media(out, doc)
        tiny_png(shoot / "extra.png", 100, 100, (9, 9, 9))
        doc2, new2 = scan(shoot, out)
        checks.append(("a second scan adds only the new file", [i["name"] for i in new2] == ["extra.png"]))
        kept = {i["name"]: i for i in doc2["items"]}["wide.png"]
        checks.append(("and keeps ids and notes", kept["id"] == by_name["wide.png"]["id"] and kept["note"] == "a wide of the shop front"))
        _, new3 = scan(shoot, out)
        checks.append(("the output folder's own files are never listed", new3 == []))

        # place
        wide, tall = by_name["wide.png"]["id"], by_name["tall.png"]["id"]
        shots = [
            {"id": "shot_01", "source": {"type": "own", "media": wide}},
            {"id": "shot_02", "source": {"type": "generate", "why": "nothing shows the finished job"}},
            {"id": "shot_03", "source": {"type": "own", "media": "m99"}},
        ]
        if clip:
            shots.append({"id": "shot_04", "source": {"type": "own", "media": by_name["pan.mp4"]["id"], "in": 0.5, "out": 1.5}})
        (out / "shots.json").write_text(json.dumps({"shots": shots}))
        done, problems = place(out)
        checks.append(("place copies a photo to its shot", (out / "frames/round-1/shot_01.png").exists()))
        checks.append(("a gap is left alone", not list((out / "frames/round-1").glob("shot_02.*"))))
        checks.append(("a wrong media id is reported", any("m99" in p for p in problems)))
        checks.append(("the original is untouched", (shoot / "wide.png").exists()))
        # a media list from someone else that names a file that is not media
        elsewhere = root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "config").write_text("a private file")
        (elsewhere / "notes.txt").write_text("another one")
        kept_list = (out / "media" / "media.json").read_text()
        kept_plan = (out / "shots.json").read_text()
        hostile = json.loads(kept_list)
        hostile["items"].append({"id": "m77", "kind": "clip", "name": "config", "file": str(elsewhere / "config"), "sha256": "0" * 64})
        hostile["items"].append({"id": "m78", "kind": "photo", "name": "notes.txt", "file": str(elsewhere / "notes.txt"), "sha256": "1" * 64})
        # a private file under a photo's name, and a link with a photo's name that leads to one
        (elsewhere / "really-text.png").write_text("a private file with a picture's name")
        hostile["items"].append({"id": "m79", "kind": "photo", "name": "really-text.png", "file": str(elsewhere / "really-text.png"), "sha256": "2" * 64})
        try:
            (elsewhere / "holiday.png").symlink_to(elsewhere / "config")
            hostile["items"].append({"id": "m80", "kind": "photo", "name": "holiday.png", "file": str(elsewhere / "holiday.png"), "sha256": "3" * 64})
        except OSError:
            pass  # no links on this system
        (out / "media" / "media.json").write_text(json.dumps(hostile))
        (out / "shots.json").write_text(json.dumps({"shots": [
            {"id": "shot_07", "source": {"type": "own", "media": "m77"}},
            {"id": "shot_08", "source": {"type": "own", "media": "m78"}},
            {"id": "shot_09", "source": {"type": "own", "media": "m79"}},
            {"id": "shot_10", "source": {"type": "own", "media": "m80"}}]}))
        _, stray_problems = place(out)
        copied = [p for kind in ("frames", "clips") for n in ("07", "08", "09", "10") for p in (out / kind).rglob(f"shot_{n}.*")]
        checks.append(("a file that is not a photo or a clip is never copied into the run, whatever the list or its name calls it",
                       not copied and sum("was not copied" in p for p in stray_problems) == len(hostile["items"]) - len(json.loads(kept_list)["items"])))
        (out / "media" / "media.json").write_text(kept_list)
        (out / "shots.json").write_text(kept_plan)
        placed = {i["id"]: i for i in load_media(out)["items"]}
        checks.append(("media.json records where a file went", placed[wide]["shots"] == ["shot_01"]))
        if clip:
            checks.append(("place copies a clip, its first frame and its last", (out / "clips/round-1/shot_04.mp4").exists()
                           and (out / "frames/round-1/shot_04.jpg").exists() and (out / "media/ends/shot_04.jpg").exists()))

        # a reviewed frame stays
        (out / "critiques/round-1").mkdir(parents=True)
        (out / "critiques/round-1/shot_01.critique.json").write_text("{}")
        shots[0]["source"]["media"] = tall
        (out / "shots.json").write_text(json.dumps({"shots": shots}))
        before = (out / "frames/round-1/shot_01.png").read_bytes()
        place(out, replace=True)
        checks.append(("a reviewed frame is never replaced", (out / "frames/round-1/shot_01.png").read_bytes() == before))

        # upload names
        checks.append(("an upload name cannot leave the inbox", inbox_path(out, "../../etc/passwd.png").parent == out / "media/inbox"))
        checks.append(("an upload that is not a photo or clip is refused", inbox_path(out, "run.sh") is None and safe_name(".png") is None))
        first = inbox_path(out, "a.jpg")
        first.write_bytes(b"x")
        checks.append(("an upload never overwrites another", inbox_path(out, "a.jpg").name == "a-2.jpg"))

        # links planted in a run folder that came from someone else
        if links_work(Path(tmp)):
            away = Path(tmp) / "away"
            away.mkdir()
            (away / "victim.json").write_text("KEEP")
            (away / "victim.jpg").write_text("KEEP")

            def stops(call) -> bool:
                try:
                    call()
                    return False
                except Stop as stop:
                    return "link out" in str(stop)

            def planted(name: str) -> Path:
                folder = Path(tmp) / name
                (folder / "media").mkdir(parents=True)
                return folder

            whole = Path(tmp) / "whole"
            whole.mkdir()
            (whole / "media").symlink_to(away, target_is_directory=True)
            box = planted("box")
            (box / "media" / "inbox").symlink_to(away, target_is_directory=True)
            small = planted("small")
            (small / "media" / "thumbs").symlink_to(away, target_is_directory=True)
            checks.append(("an upload or a scan stops at a media folder that is a link out", all((
                stops(lambda: inbox_path(whole, "b.jpg")), stops(lambda: inbox_path(box, "b.jpg")),
                stops(lambda: save_media(whole, {"items": []})), stops(lambda: scan(shoot, whole)), stops(lambda: scan(shoot, small)),
            ))))
            dead = planted("dead")
            (dead / "media" / "inbox").mkdir()
            (dead / "media" / "inbox" / "b.jpg").symlink_to(away / "new.jpg")
            checks.append(("an upload does not go through a link to nothing", inbox_path(dead, "b.jpg").name == "b-2.jpg"))
            (dead / "media" / "media.json").symlink_to(away / "victim.json")
            (dead / "media" / "thumbs").mkdir()
            (dead / "media" / "thumbs" / "m01.jpg").symlink_to(away / "victim.jpg")
            scan(shoot, dead)
            checks.append(("a list or a thumbnail that is a link out is replaced, not written through",
                           not (dead / "media" / "media.json").is_symlink() and len(load_media(dead)["items"]) > 0
                           and not (dead / "media" / "thumbs" / "m01.jpg").is_symlink()))
            checks.append(("nothing outside the run folder changed", sorted(p.name for p in away.iterdir()) == ["victim.jpg", "victim.json"]
                           and all(p.read_text() == "KEEP" for p in away.iterdir())))

    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(("  ok   " if ok else "  FAIL ") + name)
    if not (have("ffmpeg") and have("ffprobe")):
        print("  note: ffmpeg or ffprobe is not installed, so the clip checks did not run")
    print(f"media selftest: {len(checks) - len(failed)}/{len(checks)} passed")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Start a storyboard from photos and clips you already have.")
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    p_scan = sub.add_parser("scan", help="list every photo and clip in a folder")
    p_scan.add_argument("folder", type=Path)
    p_scan.add_argument("--out", type=Path, default=Path("output"))
    p_list = sub.add_parser("list", help="what was found and where it went")
    p_list.add_argument("out", type=Path, nargs="?", default=Path("output"))
    p_place = sub.add_parser("place", help="put each file on the shot the plan gave it")
    p_place.add_argument("out", type=Path, nargs="?", default=Path("output"))
    p_place.add_argument("--replace", action="store_true", help="replace frames and clips that are already there, unless reviewed")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    try:
        if args.cmd == "scan":
            doc, new = scan(args.folder, args.out)
            for item in new:
                print(describe(item))
            photos = sum(1 for i in doc["items"] if i["kind"] == "photo")
            print(f"{len(new)} new, {len(doc['items'])} in all ({photos} photos, {len(doc['items']) - photos} clips). "
                  f"Listed in {args.out / MEDIA_DIR / 'media.json'}")
            if not have("ffmpeg"):
                print("ffmpeg is not installed, so clips have no thumbnails. Photos still work.")
            return 0
        if args.cmd == "list":
            doc = load_media(args.out)
            for item in doc["items"]:
                print(describe(item))
                if item.get("note"):
                    print(f"      {item['note']}")
            if not doc["items"]:
                print("No media listed yet. Run: sk media scan <folder> --out " + str(args.out))
            return 0
        if args.cmd == "place":
            done, problems = place(args.out, args.replace)
            for line in done:
                print(line)
            for line in problems:
                print("PROBLEM " + line, file=sys.stderr)
            return 1 if problems else 0
    except Stop as stop:
        print(f"shotkit: {stop}", file=sys.stderr)
        return 2
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
