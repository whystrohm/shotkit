#!/usr/bin/env python3
"""
The Shotkit board: one page that shows a whole run.

preview.html is the page you send to a client. It is quiet, takes the brand's own
colours and prints cleanly. The board is the page you work from. It shows every shot on
a contact sheet and a timeline, the newest frame for each one, the critic's verdict and
its fixes, every prompt with a copy button, the brand lock, and whether the files still
match the hashes run.json recorded. It also carries the whole storyboard as Markdown,
so one click copies it for another model.

It needs Python 3 and nothing else. No pyyaml, no jsonschema. A storyboard with no
prompts and no frames still renders, and the board says what to do next.

Usage:
    python tools/board.py output/                 # write output/board.html
    python tools/board.py output/ --open          # write it and open it in a browser
    python tools/board.py output/ --serve         # live board on localhost: it reloads
                                                  # when files change, and a frame
                                                  # dropped on a shot is saved to
                                                  # frames/round-N/ for you
    python tools/board.py output/ --inline-images # one portable file, frames embedded
    python tools/board.py --example               # open the bundled finished run
    python tools/board.py output/ --rendered-at 2026-07-30T00:00:00Z
    python tools/board.py --selftest
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import sys
import unicodedata
import webbrowser
from pathlib import Path

from approve import status as approval_status
from _shotkit import (
    INSTALLED,
    IMAGE_EXTS,
    OVERLAY_WEIGHTS,
    PALETTE_ROW_RE,
    REPO_ROOT,
    SHOT_ID_RE,
    SKETCH_TEMPLATE,
    Stop,
    TEXT_ID_RE,
    as_overlay_ids,
    capability_map,
    files_named,
    folder_ref,
    inside,
    is_picture,
    links_work,
    own_file,
    own_page,
    is_unconfigured,
    iso_instant,
    load_json,
    lock_picture,
    parse_font_spec,
    parse_snapshot_header,
    parse_typography,
    round_dirs,
    sha256_file,
    sketch_spec,
)

TEMPLATE = REPO_ROOT / "skills" / "storyboard-html-preview" / "templates" / "board.html.tpl"

# A finished run that ships with the kit, so a new user can see a board with frames on
# it before they have made any.
EXAMPLE_DIR = (
    Path(__file__).resolve().parent / "example" if INSTALLED
    else REPO_ROOT / "examples" / "brightdock"
)

SHOT_HEADER = re.compile(r"^#\s*(?:revision\s+of\s+)?(shot_\d{2,3})\b(.*)$", re.IGNORECASE)
FILE_HEADER = re.compile(r"^#\s*([A-Za-z][A-Za-z -]*?):\s*(.+)$")
_UNSAFE_FAMILY_CHARS = re.compile(r"[^A-Za-z0-9 _-]")

MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
CLIP_EXTS = ("mp4", "mov", "m4v", "webm")
CLIP_MIME = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
MAX_MEDIA_BYTES = 2 * 1024 * 1024 * 1024
MAX_FRAME_BYTES = 40 * 1024 * 1024

# What the board counts as the files of a run, in the order it lists them.
TOP_FILES = (
    "run.json",
    "storyboard.md",
    "shots.json",
    "text-overlays.json",
    "brand-lock.snapshot.md",
)


# --------------------------------------------------------------------------
# Reading the tree
# --------------------------------------------------------------------------

def parse_prompt_file(path: Path) -> dict:
    """
    Split a prompts file into its header lines and one block per shot.

    The forge writes two shapes: a full pass, and a revision file whose blocks carry
    `# fix [...]` lines. Comment lines inside a block are annotations and never part of
    the prompt, which is the same rule copy-prompt.py applies.
    """
    meta: dict[str, str] = {}
    blocks: list[dict] = []
    current: dict | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        header = SHOT_HEADER.match(line)
        if header:
            current = {
                "shot_id": header.group(1).lower(),
                "header": line.lstrip("# ").strip(),
                "params": [],
                "fixes": [],
                "notes": [],
                "body": [],
            }
            blocks.append(current)
            continue
        if line.lstrip().startswith("#"):
            text = line.lstrip().lstrip("#").strip()
            if current is None:
                found = FILE_HEADER.match(line)
                if found:
                    meta[found.group(1).strip().lower()] = found.group(2).strip()
                continue
            lowered = text.lower()
            if lowered.startswith("params"):
                current["params"].append(text.split(":", 1)[-1].strip())
            elif lowered.startswith("fix"):
                current["fixes"].append(text)
            elif text:
                current["notes"].append(text)
            continue
        if current is not None:
            current["body"].append(line)
    for block in blocks:
        block["body"] = "\n".join(block["body"]).strip()
    return {"meta": meta, "blocks": [b for b in blocks if b["body"]]}


def generator_of(path: Path) -> tuple[str, bool]:
    """('flux', False) for flux.txt and ('flux', True) for revised-flux.txt."""
    stem = path.stem
    if stem.startswith("revised-"):
        return (stem[len("revised-"):], True)
    return (stem, False)


def read_prompts(out_dir: Path) -> tuple[dict[str, dict[str, list]], list[str]]:
    """
    Prompts by shot, then by generator, oldest round first.

    Also returns the generators seen, in the order the capability matrix lists them, so
    the tabs read the same on every board.
    """
    by_shot: dict[str, dict[str, list]] = {}
    seen: list[str] = []
    for round_no, directory in round_dirs(out_dir, "prompts"):
        for path in sorted(directory.glob("*.txt")):
            if not own_file(out_dir, path):
                continue
            generator, revised = generator_of(path)
            parsed = parse_prompt_file(path)
            if not parsed["blocks"]:
                continue
            if generator not in seen:
                seen.append(generator)
            rel = str(path.relative_to(out_dir))
            for block in parsed["blocks"]:
                by_shot.setdefault(block["shot_id"], {}).setdefault(generator, []).append(
                    {
                        "round": round_no,
                        "revised": revised,
                        "file": rel,
                        "model": parsed["meta"].get("model"),
                        "header": block["header"],
                        "params": block["params"],
                        "fixes": block["fixes"],
                        "notes": block["notes"],
                        "body": block["body"],
                    }
                )
    return (by_shot, seen)


def read_compared(out_dir: Path, data: dict, lock_names: dict[str, str]) -> list[dict]:
    """
    What a frame in a long piece was held against: each lock picture, master and
    neighbour, whether it holds, and whether that picture is still the one reviewed.
    """
    out: list[dict] = []
    for item in data.get("compared_to") or []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        ref, digest = item.get("image_ref"), item.get("image_sha256")
        changed = None
        if isinstance(ref, str) and digest:
            path = out_dir / ref
            if not own_file(out_dir, path):
                changed = "missing"
            else:
                changed = sha256_file(path) != digest
        out.append({
            "kind": item.get("kind"),
            "id": item["id"],
            "name": lock_names.get(item["id"]) or item["id"].replace("shot_", "shot "),
            "holds": bool(item.get("holds")),
            "note": item.get("note") if isinstance(item.get("note"), str) else None,
            "changed": changed,
        })
    return out


def read_critiques(out_dir: Path, lock_names: dict[str, str] | None = None,
                   kind: str = "critiques") -> dict[str, list[dict]]:
    """Every critique per shot, oldest round first. kind "critiques/sketches" reads the
    reviews of the sketches, which sit apart from the reviews of the frames."""
    by_shot: dict[str, list[dict]] = {}
    for round_no, directory in round_dirs(out_dir, kind):
        for path in sorted(directory.glob("*.json")):
            # A check is this run's own file: not hidden, not a link out of the folder.
            if not own_file(out_dir, path):
                continue
            data, err = load_json(path)
            if err or not isinstance(data, dict) or not data.get("shot_id"):
                continue
            image_ref = data.get("image_ref")
            # True: the reviewed frame is on disk and unchanged. False: it has changed.
            # "missing": the file the critic reviewed is not in this folder, which is
            # the case when a run is shared with smaller copies of its frames.
            image_ok = None
            if image_ref and data.get("image_sha256"):
                image = out_dir / str(image_ref)
                if not own_file(out_dir, image):
                    image_ok = "missing"
                else:
                    image_ok = sha256_file(image) == data["image_sha256"]
            by_shot.setdefault(data["shot_id"], []).append(
                {
                    "round": data.get("round") or round_no,
                    "file": str(path.relative_to(out_dir)),
                    "verdict": str(data.get("verdict") or "").upper() or None,
                    "confidence": data.get("confidence"),
                    "generator": data.get("generator"),
                    "model": data.get("model_version"),
                    "seed": data.get("seed"),
                    "image_ref": image_ref,
                    "image_ok": image_ok,
                    "working": [w for w in data.get("working") or [] if isinstance(w, str)],
                    "issues": [
                        {
                            "layer": i.get("layer"),
                            "severity": i.get("severity"),
                            "note": i.get("note"),
                            "fix_type": i.get("fix_type"),
                            "fix": i.get("fix"),
                        }
                        for i in data.get("issues") or []
                        if isinstance(i, dict)
                    ],
                    "post_notes": [n for n in data.get("post_notes") or [] if isinstance(n, str)],
                    "compared": read_compared(out_dir, data, lock_names or {}),
                }
            )
    for entries in by_shot.values():
        entries.sort(key=lambda c: c["round"])
    return by_shot


def read_frames(out_dir: Path, shot_id: str, inline: bool) -> list[dict]:
    """Every frame on disk for a shot, oldest round first."""
    frames: list[dict] = []
    for round_no, directory in round_dirs(out_dir, "frames"):
        for path in files_named(directory, shot_id, IMAGE_EXTS):
            if own_file(out_dir, path):
                frames.append(frame_entry(out_dir, path, round_no, inline))
                break
    if not frames:
        for path in files_named(out_dir / "generated", shot_id, IMAGE_EXTS):
            if own_file(out_dir, path):
                frames.append(frame_entry(out_dir, path, 1, inline))
                break
    return frames


def read_sketches(out_dir: Path, shot_id: str, inline: bool) -> list[dict]:
    """Every generated sketch of a shot, oldest round first: sketches/round-N/<shot>.<ext>."""
    found: list[dict] = []
    for round_no, directory in round_dirs(out_dir, "sketches"):
        for path in files_named(directory, shot_id, IMAGE_EXTS):
            if own_file(out_dir, path):
                found.append(frame_entry(out_dir, path, round_no, inline))
                break
    return found


def read_clips(out_dir: Path, shot_id: str) -> list[dict]:
    """Every clip on disk for a shot, oldest round first. Clips are never inlined."""
    clips: list[dict] = []
    for round_no, directory in round_dirs(out_dir, "clips"):
        for path in files_named(directory, shot_id, CLIP_EXTS):
            if own_file(out_dir, path):
                rel = str(path.relative_to(out_dir))
                clips.append({"round": round_no, "path": rel, "src": rel, "bytes": path.stat().st_size})
                break
    return clips


def read_source(raw) -> dict | None:
    """
    Where a shot's picture comes from, when the plan says so.

    own       a photo or clip the user brought, by its id in media/media.json, with
              why it was picked and the other files weighed for the shot
    design    a frame drawn in code from the brand lock, by the kind of card
    generate  a gap to fill with a generator, with the reason and, for a bridge
              between two shots, the shots it starts on and ends on, and the price
              quoted for it when one was asked for (nothing is sent by a quote)
    missing   a picture the story needs that the user's media does not have; it is
              shot, not generated
    """
    if not isinstance(raw, dict) or raw.get("type") not in ("own", "generate", "design", "missing"):
        return None
    source = {"type": raw["type"]}
    for key in ("media", "why", "model", "start", "end", "card", "fill"):
        if isinstance(raw.get(key), str) and raw[key].strip():
            source[key] = raw[key].strip()
    for key in ("in", "out"):
        if isinstance(raw.get(key), (int, float)) and not isinstance(raw.get(key), bool):
            source[key] = float(raw[key])
    if isinstance(raw.get("considered"), list):
        source["considered"] = [str(x) for x in raw["considered"] if isinstance(x, str)][:6]
    quote = raw.get("quote")
    if isinstance(quote, dict):
        q = {k: str(quote[k])[:300] for k in ("status", "endpoint", "note", "at", "why") if isinstance(quote.get(k), str)}
        for k in ("usd", "units"):
            if isinstance(quote.get(k), (int, float)) and not isinstance(quote.get(k), bool):
                q[k] = float(quote[k])
        source["quote"] = q
    return source


def made_after_quote(shot: dict) -> None:
    """A quoted shot that now has its clip was approved and made: the board says so, not "not run"."""
    src = shot.get("source") or {}
    q = src.get("quote")
    if src.get("type") != "generate" or not shot.get("clips") or not isinstance(q, dict) or q.get("status") != "not run":
        return
    q["status"] = "approved and made"
    for f in shot.get("flags") or []:
        if f.get("level") == "optional" and "not run" in (f.get("short") or "") + (f.get("note") or ""):
            f["level"] = "note"
            f["short"] = "generated after approval"
            f["note"] = "Optional generated transition. Approved at the quoted price and made."


FLAG_LEVELS = ("weak", "missing", "optional", "note")


def read_flags(raw) -> list[dict]:
    """What the plan or a measurement says is weak or missing about a shot, as short notes."""
    out = []
    for f in raw if isinstance(raw, list) else []:
        if not isinstance(f, dict) or f.get("level") not in FLAG_LEVELS or not isinstance(f.get("note"), str):
            continue
        out.append({"level": f["level"], "kind": str(f.get("kind") or "")[:40], "short": str(f.get("short") or "")[:80], "note": f["note"][:400]})
    return out[:6]


def read_media(out_dir: Path, inline: bool) -> dict:
    """The user's own photos and clips, as media/media.json lists them."""
    doc, err = load_json(out_dir / "media" / "media.json")
    if err or not isinstance(doc, dict):
        return {"items": [], "sources": []}
    items = []
    for raw in doc.get("items") or []:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
            continue
        thumbs = []
        for rel in raw.get("thumbs") or []:
            # A thumb is a picture of this run, named by a plain path. Anything else,
            # an address or a hidden or outside file, is left out.
            path = folder_ref(out_dir, rel)[1]
            if path is None or not own_file(out_dir, path) or not is_picture(path):
                continue
            if inline:
                thumbs.append("data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii"))
            else:
                thumbs.append(str(rel))
        items.append({
            "id": raw["id"], "name": raw.get("name"), "kind": raw.get("kind"),
            "width": raw.get("width"), "height": raw.get("height"), "aspect": raw.get("aspect"),
            "duration_s": raw.get("duration_s"), "bytes": raw.get("bytes"),
            "note": raw.get("note"), "shots": [s for s in raw.get("shots") or [] if isinstance(s, str)],
            "thumbs": thumbs,
        })
    # a board is made to be shared: a source folder shows by its name, never the path on this computer
    return {"items": items, "sources": [Path(s).name or s for s in doc.get("sources") or [] if isinstance(s, str)]}


def frame_entry(out_dir: Path, path: Path, round_no: int, inline: bool) -> dict:
    # A portable board carries the picture's bytes. A file that is a link out of the run
    # folder is shown by its path only, never embedded.
    inline = inline and inside(out_dir, path)
    rel = str(path.relative_to(out_dir))
    if inline:
        mime = MIME.get(path.suffix.lstrip(".").lower(), "image/png")
        src = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    else:
        src = rel
    return {"round": round_no, "path": rel, "src": src, "bytes": path.stat().st_size}


def read_locks(out_dir: Path, shots_doc: dict, shots: list[dict], inline: bool) -> list[dict]:
    """
    The locks of a long piece, each with its approved picture when there is one.

    A lock's picture is the file its `image` names, or locks/<id>.<ext>. shots.json is
    written once, so a picture made later is found by its name, not by an edit to the plan.
    """
    locks: list[dict] = []
    for raw in shots_doc.get("locks") or []:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
            continue
        lid = raw["id"]
        found = lock_picture(out_dir, raw)
        picture = frame_entry(out_dir, found, 0, inline) if found else None
        locks.append({
            "id": lid,
            "kind": raw.get("kind"),
            "name": raw.get("name") or lid,
            "sentence": raw.get("sentence"),
            "states": [{"from_scene": s.get("from_scene"), "state": s.get("state")}
                       for s in raw.get("states") or [] if isinstance(s, dict)],
            "picture": picture,
            "shots": [s["id"] for s in shots if lid in (s.get("locks") or [])],
        })
    return locks


def read_scenes(shots_doc: dict, shots: list[dict], lock_names: dict[str, str]) -> list[dict]:
    """The scenes of a long piece: where, when, in what light, who, and which shots."""
    scenes: list[dict] = []
    for raw in shots_doc.get("scenes") or []:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
            continue
        members = [s for s in shots if s.get("scene") == raw["id"]]
        seconds = sum(float(s["end"]) - float(s["start"]) for s in members
                      if isinstance(s.get("start"), (int, float)) and isinstance(s.get("end"), (int, float)))
        scenes.append({
            "id": raw["id"],
            "n": raw["id"].replace("scene_", ""),
            "title": raw.get("title") or raw["id"],
            "section": raw.get("section"),
            "hour": raw.get("hour"),
            "light": raw.get("light"),
            "weather": raw.get("weather"),
            "purpose": raw.get("purpose"),
            "place": lock_names.get(raw.get("place")),
            "who": [{"name": lock_names.get(w.get("lock"), w.get("lock")), "side": w.get("side"), "where": w.get("where")}
                    for w in raw.get("who") or [] if isinstance(w, dict)],
            "shots": [s["id"] for s in members],
            "seconds": round(seconds, 2),
        })
    return scenes


def read_brand(path: Path) -> dict:
    """Palette rows, fonts and the snapshot header from a brand lock."""
    if not path.exists():
        return {"found": False, "palette": [], "fonts": {}, "name": None}
    text = path.read_text(encoding="utf-8")
    palette = []
    for line in text.splitlines():
        row = PALETTE_ROW_RE.match(line)
        if not row:
            continue
        role, hex_val = row.group(1).strip(), row.group(2).strip()
        if hex_val.startswith("#_"):
            continue
        cells = [c.strip() for c in line[row.end():].split("|") if c.strip()]
        palette.append({"role": role, "hex": hex_val.upper(), "use": cells[0] if cells else ""})
    fonts = {k: v for k, v in parse_typography(text).items() if v}
    name = None
    found = re.search(r"^\*\*Brand:\*\*\s*(.+)$", text, re.MULTILINE)
    if found:
        name = found.group(1).strip()
    header = parse_snapshot_header(text)
    return {
        "found": True,
        "name": name,
        "palette": palette,
        "fonts": fonts,
        "source": header.get("source"),
        "snapshot_taken": header.get("snapshot_taken"),
        "unconfigured": is_unconfigured(text),
        "markdown": text,
    }


def overlay_style(overlay: dict) -> dict:
    """The optional type treatment on an overlay, kept only where it is usable."""
    style: dict = {}
    content = overlay.get("content") if isinstance(overlay.get("content"), str) else ""
    kicker = overlay.get("kicker")
    if isinstance(kicker, str) and kicker.strip():
        style["kicker"] = kicker.strip()[:48]
    emphasis = overlay.get("emphasis")
    if isinstance(emphasis, str) and emphasis and emphasis in content:
        style["emphasis"] = emphasis
    for key in ("accent", "plate"):
        value = overlay.get(key)
        if isinstance(value, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            style[key] = value
    if overlay.get("treatment") in ("plain", "plate", "lockup"):
        style["treatment"] = overlay["treatment"]
    if overlay.get("case") in ("sentence", "upper"):
        style["case"] = overlay["case"]
    if overlay.get("emphasis_style") in ("bar", "color"):
        style["emphasis_style"] = overlay["emphasis_style"]
    return style


def css_family(value: str | None) -> str | None:
    family = parse_font_spec(value)["family"]
    clean = _UNSAFE_FAMILY_CHARS.sub("", family or "").strip()
    return clean or None


def font_links(families: list[tuple[str, int]]) -> list[str]:
    """One Google Fonts stylesheet per family the overlays use."""
    weights: dict[str, set[int]] = {}
    for family, weight in families:
        weights.setdefault(family, set()).update({weight, 400})
    links = []
    for family in sorted(weights):
        axis = ";".join(str(w) for w in sorted(weights[family]))
        links.append(
            "https://fonts.googleapis.com/css2?family="
            + family.replace(" ", "+")
            + f":wght@{axis}&display=swap"
        )
    return links


def check_inputs(out_dir: Path, run_doc: dict) -> list[dict]:
    """The files of the run, each with its hash and whether run.json still agrees."""
    inputs = run_doc.get("inputs") or {}
    pinned = {}
    for key in ("shots", "text_overlays", "brand_lock"):
        ref, sha = inputs.get(f"{key}_ref"), inputs.get(f"{key}_sha256")
        if ref and sha:
            pinned[ref] = sha
    for entry in run_doc.get("rounds") or []:
        for prompt in entry.get("prompts") or []:
            if prompt.get("ref") and prompt.get("sha256"):
                pinned[prompt["ref"]] = prompt["sha256"]

    files: list[dict] = []
    listed: set[str] = set()

    def add(rel: str) -> None:
        path = out_dir / rel
        if rel in listed or not own_file(out_dir, path):
            return
        listed.add(rel)
        sha = sha256_file(path)
        state = "unpinned"
        if rel in pinned:
            state = "match" if pinned[rel] == sha else "changed"
        files.append({"path": rel, "bytes": path.stat().st_size, "sha": sha[:12], "state": state})

    for name in TOP_FILES:
        add(name)
    for kind in ("prompts", "frames", "clips", "critiques", "sketches", "prompts/sketches", "critiques/sketches"):
        for _, directory in round_dirs(out_dir, kind):
            for path in sorted(directory.iterdir()):
                if path.is_file() and not path.name.startswith("."):
                    add(str(path.relative_to(out_dir)))
    for rel, _ in pinned.items():
        # Only a plain path in this folder is reported as missing. The list never says
        # whether a path outside it exists.
        if rel not in listed and folder_ref(out_dir, rel)[1] is not None and not (out_dir / rel).exists():
            files.append({"path": rel, "bytes": 0, "sha": "", "state": "missing"})
    return files


# --------------------------------------------------------------------------
# Status, next step, Markdown
# --------------------------------------------------------------------------

def shot_status(shot: dict) -> str:
    """
    One word for where a shot stands.

    plan     no prompt has been written for it
    frame    it has a prompt and no frame
    check    its newest frame has not been reviewed
    revise   its newest frame came back REVISE, or REJECT
    accept   its newest frame is ACCEPT
    missing  an optional shot the user's media does not have, to shoot
    optional an optional generated shot, such as a bridge, that has not been made
    shoot    a shot the plan says is filmed, with no picture yet. It needs no prompt.
    """
    frames, critiques = shot["frames"], shot["critiques"]
    if shot.get("optional") and not frames and not shot.get("clips"):
        return "missing" if (shot.get("source") or {}).get("type") == "missing" else "optional"
    if (shot.get("source") or {}).get("type") == "missing" and not frames and not shot.get("clips"):
        return "shoot"
    if not frames:
        if shot.get("clips"):
            return "check"  # a bridge is a clip with no still of its own
        return "frame" if shot["prompts"] else "plan"
    newest = frames[-1]["round"] if frames else shot["clips"][-1]["round"]
    reviewed = [c for c in critiques if c["round"] == newest]
    if not reviewed:
        return "check"
    verdict = reviewed[-1]["verdict"]
    if verdict == "ACCEPT":
        return "accept"
    return "revise"


def sketch_status(shot: dict) -> str | None:
    """
    Where a shot's generated sketch stands. None when it has none.

    check   the newest sketch has not been reviewed
    revise  the newest sketch came back REVISE or REJECT: remake only this one
    accept  the newest sketch is ACCEPT: make the frame from it
    """
    if not shot.get("sketches"):
        return None
    newest = shot["sketches"][-1]["round"]
    reviewed = [c for c in shot.get("sketch_reviews") or [] if c["round"] == newest]
    if not reviewed:
        return "check"
    return "accept" if reviewed[-1]["verdict"] == "ACCEPT" else "revise"


def sketches(n: int) -> str:
    return "1 sketch" if n == 1 else f"{n} sketches"


def count(n: int, word: str = "shot") -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def long_next_step(shots: list[dict], film: list[dict], locks: list[dict]) -> dict | None:
    """
    The next step for a piece planned in scenes, while pictures are still to be made.

    The order holds a long piece together: a picture for each lock, then each scene's
    master from those, then the rest as edits of the master. Returns None once every
    shot to generate has a frame, and the usual check and revise steps take over.
    """
    also = []
    if film:
        also.append({
            "label": f"{count(len(film))} to film. To see each one as a picture before the "
                     "shoot, turn its sketch into a frame.",
            "say": "Turn the sketches of the shots to film into frames, from the lock pictures, "
                   "then update the board.",
        })
    waiting = [s for s in shots if not s["frames"] and not s.get("clips")
               and (s.get("source") or {}).get("type") not in ("own", "design")]
    cards = [s for s in shots if (s.get("source") or {}).get("type") == "design"]
    if film and len(cards) == len(shots):
        open_cards = [s["id"] for s in cards if not s["frames"]]
        return {
            "title": "Ready to shoot",
            "body": f"All {count(len(film))} are to film. Export gives the shot list in the "
                    "order of the cut. Group it by place, light and setup for the shoot."
                    + (f" {count(len(open_cards), 'card')} still to design: {', '.join(open_cards)}."
                       if open_cards else ""),
            "say": None, "also": also,
        }
    if not waiting and not film:
        return None
    open_locks = [k for k in locks if k.get("kind") != "look" and not k.get("picture")]
    if open_locks:
        names = ", ".join(k["name"] for k in open_locks[:8]) + (" and more" if len(open_locks) > 8 else "")
        return {
            "title": "Make the lock pictures",
            "body": f"{count(len(open_locks), 'lock')} with no picture yet: {names}. Each person, "
                    "place and prop gets one approved picture before any shot is made. It is what "
                    "keeps a face the same from the first shot to the last. Settle the look first, "
                    "on three test stills.",
            "say": "Make the lock pictures for output/, the look first, and show me before any shot.",
            "also": also,
        }
    # Sketch first: every shot as a pencil sketch, checked and remade, before any frame.
    # A miss here costs one cheap picture and changes nothing else.
    # Shots to film are sketched too: the sketch is the crew's picture of the shot.
    sketchable = sorted((s for s in waiting + film if not s.get("optional")), key=lambda s: s["id"])
    unsketched = [s for s in sketchable if not s.get("sketches")]
    uses_sketches = any(s.get("sketches") for s in shots + film)
    started = any(s["frames"] or s.get("clips") for s in shots)
    if sketchable and (uses_sketches or not started):
        # The sketch steps already cover the shots to film, so the hint about turning
        # their drawn panels into frames would only repeat the count.
        also = []
    if sketchable and not uses_sketches and not started:
        return {
            "title": "Sketch every shot",
            "body": f"{count(len(sketchable))} to sketch, in pencil, with the lock pictures as "
                    "references. You see the whole piece before a single frame is made, and a "
                    "sketch that misses costs one cheap picture to remake.",
            "say": "Sketch every shot for output/ from the lock pictures, then check the sketches.",
            "also": also + [{"label": "Skip the sketches and make the frames straight away.",
                             "say": "Make the scene masters for output/ from the lock pictures, then update the board."}],
        }
    to_check = [s for s in sketchable if s.get("sketch_status") == "check"]
    if uses_sketches and to_check:
        return {
            "title": "Check the sketches",
            "body": f"{sketches(len(to_check))} not checked yet. Each is held against its "
                    "shot: who is in it and how many times, the framing, the place, and the faces "
                    "against the lock pictures.",
            "say": "Check the new sketches in output/, then update the board.",
            "also": also,
        }
    misses = [s for s in sketchable if s.get("sketch_status") == "revise"]
    if misses:
        return {
            "title": "Remake the sketches that missed",
            "body": f"{sketches(len(misses))} to remake: {', '.join(s['id'] for s in misses[:12])}. "
                    "Only these are made again. The rest stay as they are.",
            "say": "Revise the prompts of the sketches that missed in output/ and remake only those.",
            "also": also,
        }
    if uses_sketches and unsketched:
        return {
            "title": "Sketch the rest",
            "body": f"{count(len(unsketched))} with no sketch yet: {', '.join(s['id'] for s in unsketched[:12])}.",
            "say": "Sketch the shots in output/ that have no sketch yet, then check them.",
            "also": also,
        }
    if uses_sketches:
        todo = [s for s in sketchable if not s["frames"]]
        if not todo:
            return None
        return {
            "title": "Make the frames from the sketches",
            "body": f"Every sketch is approved. {count(len(todo))} to make, each from its sketch "
                    "and the lock pictures, so the photograph lands on the pencil lines.",
            "say": "Make the frames for output/ from the approved sketches and the lock pictures, then update the board.",
            "also": also,
        }
    if not waiting:
        return None
    masters = [s for s in waiting if s.get("setup") in ("master", "establishing")]
    if masters:
        return {
            "title": "Make the scene masters",
            "body": f"{count(len(masters), 'master')} to make: {', '.join(s['id'] for s in masters[:12])}. "
                    "A master shows everyone in the scene, in its place and its light. It is made "
                    "from the lock pictures, and the rest of the scene is made from it.",
            "say": "Make the scene masters for output/ from the lock pictures, then update the board.",
            "also": also,
        }
    return {
        "title": "Make the rest of the shots",
        "body": f"{count(len(waiting))} to make. A shot that names a master is made as an edit of "
                "it, so the place, the light and the clothes match. Only the camera moves.",
        "say": "Make the remaining shots for output/ as edits of each scene's master, then update the board.",
        "also": also,
    }


def next_step(shots: list[dict], generators: list[str], rounds: int, media: list[dict] | None = None,
              long: dict | None = None) -> dict:
    """What to do next, and the line to type in Claude to do it."""
    media = media or []
    if not shots:
        if not media:
            return {
                "title": "Add your photos and clips",
                "body": "Drop them on this page, or point Shotkit at a folder. Nothing is "
                        "uploaded anywhere: the files stay on this computer.",
                "say": "/shotkit a 30-second video from the photos and clips in ~/Desktop/shoot",
                "also": [
                    {"label": "No footage yet. Start from a brief.",
                     "say": "/shotkit a 30-second explainer for our studio, 9:16"},
                    {"label": "A trailer, a film or a scene. Claude asks its questions first, "
                              "then plans it in scenes.",
                     "say": "/shotkit plan a two-minute trailer from the script in script.md"},
                ],
            }
        unseen = [m["id"] for m in media if not m.get("note")]
        return {
            "title": "Plan from this media",
            "body": f"{count(len(media), 'file')} listed"
                    + (f", {len(unseen)} not looked at yet" if unseen else ", all looked at")
                    + ". Claude looks at each one, plans the shots around what is there, and "
                      "marks the gaps a generator can fill.",
            "say": "/shotkit plan a 30-second video from the media in output/, 9:16",
            "also": [
                {"label": "A longer piece from the same media, planned in scenes.",
                 "say": "/shotkit plan a three-minute film from the media in output/, 16:9"},
            ],
        }
    film = [s for s in shots if s["status"] == "shoot"]
    # a shot to film that has a still is not filmed yet: the still stands in for it
    stand_ins = [s for s in shots if (s.get("source") or {}).get("type") == "missing"
                 and not s.get("optional") and s["frames"]]
    extra = [s for s in shots if s["status"] in ("missing", "optional")]
    shots = [s for s in shots if s["status"] not in ("missing", "optional", "shoot")]
    if long is not None:
        step = long_next_step(shots, film, long.get("locks") or [])
        if step:
            return step
    if not shots:
        if film:
            return {"title": "Ready to shoot", "body": f"All {count(len(film))} in this plan are to film.", "say": None}
        return {"title": "Add your photos and clips", "body": "Every shot in this plan is optional.", "say": None}
    aside = ""
    if extra or film:
        miss = [s["id"] for s in extra if s["status"] == "missing"]
        opt = [s["id"] for s in extra if s["status"] == "optional"]
        aside = (" " + " ".join(x for x in (
            f"{count(len(film))} to film." if film else "",
            f"{count(len(miss), 'missing picture')} to shoot ({', '.join(miss)})." if miss else "",
            f"{count(len(opt), 'optional generated shot')}, not run ({', '.join(opt)})." if opt else "") if x))
    gaps = [s["id"] for s in shots if (s.get("source") or {}).get("type") == "generate" and not s["frames"]]
    by = {}
    for shot in shots:
        by.setdefault(shot["status"], []).append(shot["id"])
    total = len(shots)

    def ids(key: str) -> str:
        return ", ".join(by.get(key, []))

    if by.get("plan"):
        return {
            "title": "Write the prompts",
            "body": f"{len(by['plan'])} of {count(total)} have no prompt yet. Name the "
                    "generator you use and Shotkit writes one prompt per shot for it.",
            "say": "Write Flux and Kling prompts for output/shots.json, then update the board.",
        }
    if by.get("frame") and gaps and set(by["frame"]) <= set(gaps):
        return {
            "title": "Fill the gaps",
            "body": f"Your own media covers the rest. {count(len(gaps))} still "
                    f"{'needs' if len(gaps) == 1 else 'need'} a picture: {', '.join(gaps)}. "
                    "Each has a prompt. Make them in your generator, shoot them, or let "
                    "Shotkit make them with your fal.ai key.",
            "say": ("Make the bridge clips with Kling on fal, then update the board."
                    if all(s["source"].get("start") and s["source"].get("end") for s in shots if s["id"] in gaps)
                    else "Fill the gaps with Flux on fal, then update the board."),
        }
    if by.get("frame"):
        target = f"frames/round-{max(rounds, 1)}/"
        return {
            "title": "Make the frames",
            "body": f"Waiting for a frame: {ids('frame')}. "
                    "Copy each prompt into your generator and save the result as "
                    f"{target}shot_NN.png, or drop it on the shot on a live board. With a "
                    "fal.ai key, Shotkit can make them for you.",
            "say": "Make the frames with Flux on fal, then update the board.",
        }
    if by.get("check"):
        return {
            "title": "Check the frames",
            "body": f"Not reviewed yet: {ids('check')}. "
                    "The critic compares each one with its shot and the brand lock.",
            "say": "Check the new frames in output/frames against the storyboard, then update the board.",
        }
    if by.get("revise"):
        own = [s["id"] for s in shots if s["status"] == "revise" and (s.get("source") or {}).get("type") == "own"]
        if own and len(own) == len(by["revise"]):
            # the user's own media came back: there is no prompt to rewrite, only a different take to choose
            return {
                "title": "Choose another take",
                "body": f"The check sent back {', '.join(own)}, on your own media. Pick a different file or other "
                        f"seconds for {'it' if len(own) == 1 else 'them'}, crop, or drop {'it' if len(own) == 1 else 'them'} from the cut.{aside}",
                "say": None,
            }
        unprompted = [s["id"] for s in shots if s["status"] == "revise" and not s["prompts"]]
        if unprompted and len(unprompted) == len(by["revise"]):
            # pictures made outside Shotkit, or stills that stand in for shots to film: no prompt file to rewrite
            return {
                "title": "Make these frames again",
                "body": f"{count(len(unprompted))} came back for another pass: {', '.join(unprompted)}. "
                        f"No prompt file is part of this run, so each shot's check is the brief: it says what "
                        f"differs and what to change. The new frames go in the next round.{aside}",
                "say": "List what each REVISE shot needs, in order, then update the board when the new frames are in.",
            }
        open_ids = []
        for shot in shots:
            if shot["status"] != "revise":
                continue
            newest_frame = shot["frames"][-1]["round"]
            newest_prompt = max(
                (p["round"] for runs in shot["prompts"].values() for p in runs), default=0
            )
            if newest_prompt <= newest_frame:
                open_ids.append(shot["id"])
        if open_ids:
            return {
                "title": "Revise the prompts",
                "body": f"{count(len(open_ids))} came back for another pass: "
                        f"{', '.join(open_ids)}. Shotkit rewrites only those prompts, "
                        "using the critic's fixes.",
                "say": "Revise the prompts for the shots marked REVISE, then update the board.",
            }
        return {
            "title": "Make the revised frames",
            "body": f"Revised prompts are written for {ids('revise')}. Make the new "
                    f"frames and save them to frames/round-{rounds}/.",
            "say": None,
        }
    return {
        "title": "Every shot is accepted",
        "body": f"Each of the {count(total)} has an accepted frame.{aside}"
                + (f" {count(len(stand_ins))} of them {'is' if len(stand_ins) == 1 else 'are'} still to film: "
                   f"the frame stands in until the shoot." if stand_ins else "")
                + " Use Export for carousel stills, a deck "
                "or a rough cut. Or send preview.html for review, or hand shots.json and "
                "text-overlays.json to the edit.",
        "say": "Render the client preview for output/ and open it.",
    }


def storyboard_markdown(data: dict) -> str:
    """The whole run as Markdown, written to be pasted into another model."""
    project, series = data["project"], data["series_lock"]
    lines = [
        f"# {project['title']}",
        "",
        f"Storyboard made with Shotkit. {project['duration_s']} seconds, {project['aspect']}, "
        f"{len(data['shots'])} shots, framework: {project.get('framework') or 'not specified'}.",
        f"Run {data['run']['id']}, started {data['run']['created_at']}.",
        "",
        "## Series lock",
        "",
        ("These hold for a shot that belongs to no scene. A shot in a scene is held by its "
         "locks and its scene's light, below." if data.get("scenes") else "These hold for every shot."),
        "",
        f"- Character: {series.get('character')}",
        f"- Environment: {series.get('environment')}",
        f"- Lighting: {series.get('lighting')}",
        f"- Color grade: {series.get('color_grade')}",
        "",
    ]
    brand = data["brand"]
    if brand.get("palette"):
        lines += ["## Brand", ""]
        if brand.get("name"):
            lines.append(f"- Brand: {brand['name']}")
        for row in brand["palette"]:
            use = f" ({row['use']})" if row.get("use") else ""
            lines.append(f"- {row['role']}: {row['hex']}{use}")
        for key, label in (("display_font", "Display font"), ("body_font", "Body font"), ("mono_font", "Mono font")):
            if brand["fonts"].get(key):
                lines.append(f"- {label}: {brand['fonts'][key]}")
        lines.append("")
    if data.get("scenes"):
        lines += ["## Scenes", "", "One place, one hour and one light each.", ""]
        for scene in data["scenes"]:
            who = ", ".join(
                w["name"] + (f" {w['side']}" if w.get("side") else "") for w in scene.get("who") or [])
            parts = [f"{label}: {scene[key]}" for key, label in
                     (("hour", "hour"), ("light", "light"), ("weather", "weather"), ("place", "place"))
                     if scene.get(key)]
            if who:
                parts.append(f"who: {who}")
            lines.append(f"- {scene['id']}, {scene['title']}. " + ". ".join(parts) + ".")
        lines.append("")
    if data.get("locks"):
        lines += ["## Locks", "",
                  "Each sentence goes into a prompt word for word, or the lock's picture is passed with it.", ""]
        for lock in data["locks"]:
            picture = f" Picture: {lock['picture']['path']}." if lock.get("picture") else " No picture yet."
            lines.append(f"- {lock['id']} ({lock['kind']}): {lock.get('sentence') or 'no sentence'}{picture}")
            for state in lock.get("states") or []:
                lines.append(f"  - From {state['from_scene']}: {state['state']}")
        lines.append("")
    lines += ["## Shots", ""]
    for shot in data["shots"]:
        lines += shot_markdown(shot, heading="###")
    return "\n".join(lines).rstrip() + "\n"


def shot_markdown(shot: dict, heading: str = "##") -> list[str]:
    spec = ", ".join(
        str(v) for v in (shot["framing"], shot["angle"], shot["motion"]) if v
    )
    if shot.get("depth_of_field"):
        spec += f", {shot['depth_of_field']} depth of field"
    lines = [
        f"{heading} {shot['id']} · {shot['beat']} · {shot['start']}s to {shot['end']}s",
        "",
        f"- Camera: {spec}",
        f"- Subject: {shot['subject']}",
    ]
    if shot.get("vo"):
        lines.append(f"- Voiceover: \"{shot['vo']}\"")
    if shot.get("scene"):
        cam = ", ".join(str(x) for x in (shot.get("setup"), f"{shot['lens_mm']} mm" if shot.get("lens_mm") else None) if x)
        lines.append(f"- Scene: {shot['scene']}" + (f" ({cam})" if cam else ""))
    if shot.get("locks"):
        lines.append(f"- Locks: {', '.join(shot['locks'])}")
    if shot.get("derives_from"):
        lines.append(f"- Coverage of: {shot['derives_from']}")
    if shot.get("speech"):
        sp = shot["speech"]
        lines.append(f"- Line: {sp.get('speaker')}: \"{sp.get('line')}\""
                     + (" (on camera)" if sp.get("on_camera") else " (heard over the picture)"))
    for overlay in shot["overlays"]:
        lines.append(
            f"- On-screen text: \"{overlay['content']}\" ({overlay['position_label']}, "
            f"{overlay['size']}, in at {overlay['enter_at']}s, out at {overlay['exit_at']}s)"
        )
    lines.append(f"- Why: {shot['rationale']}")
    source = shot.get("source")
    if source and source["type"] == "own":
        cut = f", {source['in']}s to {source['out']}s" if "in" in source and "out" in source else ""
        lines.append(f"- Picture: the user's own media {source.get('media', '')}{cut}")
        if source.get("why"):
            lines.append(f"- Why this pick: {source['why']}")
    elif source and source["type"] == "missing":
        why = source.get("why") or ""
        lines.append(((f"- Picture: {why}" if why.lower().startswith("to film") else f"- Picture: to film. {why}")
                      if shot.get("scene") else
                      f"- Picture: missing from the user's media, to shoot. {source.get('why', '')}").rstrip())
    elif source:
        bridge = f" It starts on {source['start']} and ends on {source['end']}." if "start" in source and "end" in source else ""
        lines.append(f"- Picture: to be generated. {source.get('why', '')}{bridge}".rstrip())
    for flag in shot.get("flags") or []:
        lines.append(f"- Flag ({flag['level']}): {flag['note']}")
    if (shot.get("source") or {}).get("quote"):
        q = shot["source"]["quote"]
        lines.append(f"- Quote: {'$%.2f' % q['usd'] if 'usd' in q else 'not priced'}, {q.get('status', 'not run')}")
    if shot["critiques"]:
        last = shot["critiques"][-1]
        lines.append(f"- Latest check: {last['verdict']}, round {last['round']}")
        for issue in last["issues"]:
            lines.append(f"  - {issue['layer']} ({issue['severity']}): {issue['note']} Fix: {issue['fix']}")
        for item in last.get("compared") or []:
            lines.append(
                f"  - Held against {item.get('kind')} {item.get('id') or item.get('name')}: "
                + ("holds" if item.get("holds") else "does not hold")
                + (f". {item['note']}" if item.get("note") else ""))
    lines.append("")
    return lines


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------

def build(out_dir: Path, inline_images: bool = False, rendered_at: str | None = None,
          live: bool = False, web_fonts: bool = True) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    media = read_media(out_dir, inline_images)
    shots_doc, err = load_json(out_dir / "shots.json")
    if err or not isinstance(shots_doc, dict):
        if (out_dir / "shots.json").exists() or not (live or media["items"]):
            raise SystemExit(f"ERROR: {err or 'shots.json is not an object'}")
        # No plan yet: a board that only holds the photos and clips to plan from.
        shots_doc = {"project": {"title": "New storyboard"}, "shots": []}

    overlays_doc, ov_err = load_json(out_dir / "text-overlays.json")
    overlays_by_id = {}
    if not ov_err and isinstance(overlays_doc, dict):
        # An overlay id becomes part of a file name in an export, so only a real one is kept.
        overlays_by_id = {
            o["id"]: o for o in overlays_doc.get("overlays") or []
            if isinstance(o, dict) and isinstance(o.get("id"), str) and TEXT_ID_RE.match(o["id"])
        }

    run_doc, run_err = load_json(out_dir / "run.json")
    if run_err or not isinstance(run_doc, dict):
        run_doc = {}
        if shots_doc.get("shots"):
            warnings.append("no run.json in this folder, so the board cannot check the files against it")

    project = shots_doc.get("project") or {}
    brand_ref, brand_path = folder_ref(out_dir, shots_doc.get("brand_lock_ref"), "brand-lock.snapshot.md")
    if brand_path is not None and (own_file(out_dir, brand_path) or not brand_path.exists()):
        brand = read_brand(brand_path)
    else:
        # The lock's whole text goes into the page. A plan that points it outside the
        # run folder would put some other file there, so it is treated as missing.
        brand = {"found": False, "palette": [], "fonts": {}, "name": None}
        warnings.append(f"brand lock {brand_ref} is outside this folder, so it was not read")
    brand["ref"] = brand_ref
    if not brand["found"] and shots_doc.get("shots") and brand_path is not None:
        warnings.append(f"brand lock {brand_ref} is missing")

    prompts_by_shot, generators_seen = read_prompts(out_dir)
    lock_names = {
        lk["id"]: lk.get("name") or lk["id"]
        for lk in shots_doc.get("locks") or [] if isinstance(lk, dict) and isinstance(lk.get("id"), str)
    }
    critiques_by_shot = read_critiques(out_dir, lock_names)
    sketch_reviews = read_critiques(out_dir, lock_names, "critiques/sketches")
    caps = capability_map()
    order = list(caps)
    generators_seen.sort(key=lambda g: order.index(g) if g in order else len(order))
    generators = [
        {
            "id": g,
            "name": (caps.get(g) or {}).get("display_name") or g,
            "model": (caps.get(g) or {}).get("model_version"),
            "motion": bool((caps.get(g) or {}).get("supports_motion")),
        }
        for g in generators_seen
    ]

    overlay_families: list[tuple[str, int]] = []
    shots: list[dict] = []
    order = [r.get("id") if isinstance(r, dict) else None for r in shots_doc.get("shots") or []]
    for at, raw in enumerate(shots_doc.get("shots") or []):
        shot_id = raw.get("id")
        if not isinstance(shot_id, str) or not SHOT_ID_RE.match(shot_id):
            warnings.append(f"skipped a shot with an unusable id: {shot_id!r}")
            continue
        overlays = []
        for oid in as_overlay_ids(raw.get("on_screen_text")):
            overlay = overlays_by_id.get(oid)
            if overlay is None:
                warnings.append(f"{shot_id} names overlay {oid}, which is not in text-overlays.json")
                continue
            spec = parse_font_spec(overlay.get("font"))
            weight = OVERLAY_WEIGHTS.get(str(overlay.get("weight") or "").lower(), spec["weight"] or 400)
            family = css_family(overlay.get("font"))
            if family:
                overlay_families.append((family, weight))
            position = overlay.get("position")
            overlays.append(
                {
                    "id": oid,
                    "content": overlay.get("content"),
                    "font": overlay.get("font"),
                    "family": family,
                    "weight": weight,
                    "color": overlay.get("color"),
                    "size": overlay.get("size"),
                    "position": position if isinstance(position, str) else "custom",
                    "xy": position if isinstance(position, dict) else None,
                    "position_label": position if isinstance(position, str)
                    else f"x{(position or {}).get('x')}% y{(position or {}).get('y')}%",
                    "enter_at": (overlay.get("enter") or {}).get("at"),
                    "enter_animation": (overlay.get("enter") or {}).get("animation"),
                    "exit_at": (overlay.get("exit") or {}).get("at"),
                    "exit_animation": (overlay.get("exit") or {}).get("animation"),
                    **overlay_style(overlay),
                }
            )
        shot = {
            "id": shot_id,
            "n": shot_id.replace("shot_", ""),
            "beat": raw.get("beat"),
            "start": raw.get("start"),
            "end": raw.get("end"),
            "framing": raw.get("framing"),
            "angle": raw.get("angle"),
            "motion": raw.get("motion"),
            "depth_of_field": raw.get("depth_of_field"),
            "subject": raw.get("subject"),
            "vo": raw.get("vo"),
            "rationale": raw.get("rationale"),
            "overlays": overlays,
            "frames": read_frames(out_dir, shot_id, inline_images),
            "clips": read_clips(out_dir, shot_id),
            "sketches": read_sketches(out_dir, shot_id, inline_images),
            "sketch_reviews": sketch_reviews.get(shot_id, []),
            "critiques": critiques_by_shot.get(shot_id, []),
            "prompts": prompts_by_shot.get(shot_id, {}),
            "source": read_source(raw.get("source")),
            "flags": read_flags(raw.get("flags")),
            "optional": raw.get("optional") is True,
        }
        # Long form: the scene, the camera position, the lens, the locks and the line.
        for key in ("scene", "setup", "derives_from"):
            if isinstance(raw.get(key), str):
                shot[key] = raw[key]
        if isinstance(raw.get("lens_mm"), (int, float)) and not isinstance(raw.get("lens_mm"), bool):
            shot["lens_mm"] = raw["lens_mm"]
        if isinstance(raw.get("locks"), list):
            shot["locks"] = [x for x in raw["locks"] if isinstance(x, str)]
        speech = raw.get("speech")
        if isinstance(speech, dict) and isinstance(speech.get("line"), str):
            shot["speech"] = {"speaker": str(speech.get("speaker") or ""), "line": speech["line"],
                              "on_camera": speech.get("on_camera") is True}
        made_after_quote(shot)
        shot["status"] = shot_status(shot)
        # No frame and no clip yet: the page draws a storyboard sketch from the plan.
        drawn = sketch_spec(
            raw, project.get("aspect") or "16:9", [o["position"] for o in overlays],
            order[at - 1] if at else None, order[at + 1] if at + 1 < len(order) else None)
        shot["sketch"] = None if shot["frames"] or shot["clips"] or shot["sketches"] else drawn
        # A long piece keeps the drawing after the picture arrives, so the board can show
        # the plan and the frame it became, one over the other. A generated sketch takes
        # the place of the drawn one.
        if (raw.get("scene") and (shot["frames"] or shot["clips"])) and not shot["sketches"]:
            shot["drawing"] = drawn
        shot["sketch_status"] = sketch_status(shot)
        shots.append(shot)

    rounds = max(
        [n for n, _ in round_dirs(out_dir, "prompts")]
        + [n for n, _ in round_dirs(out_dir, "frames")]
        + [0]
    )
    files = check_inputs(out_dir, run_doc)
    changed = [f["path"] for f in files if f["state"] in ("changed", "missing")]
    if changed:
        warnings.append("changed since run.json recorded them: " + ", ".join(changed))

    inputs = run_doc.get("inputs") or {}
    data = {
        "shotkit_version": run_doc.get("shotkit_version"),
        "project": {
            "title": project.get("title") or "Untitled storyboard",
            "duration_s": project.get("duration_s"),
            "aspect": project.get("aspect") or "16:9",
            "framework": project.get("framework"),
            "form": project.get("form"),
            "kind": project.get("kind"),
            "lenses_mm": project.get("lenses_mm"),
        },
        "run": {
            "id": run_doc.get("run_id") or "not recorded",
            "created_at": run_doc.get("created_at") or "not recorded",
            "brand_source": inputs.get("brand_lock_source") or brand.get("source"),
            "brand_configured": inputs.get("brand_lock_configured"),
            "rounds": [
                {"round": r.get("round"), "started_at": r.get("started_at"), "reason": r.get("reason")}
                for r in run_doc.get("rounds") or []
                if isinstance(r, dict)
            ],
        },
        "approvals": [
            {"by": a["by"], "at": a["at"], "what": a["what"], "note": a.get("note"),
             "holds": a["holds"], "why": a["why"]}
            for a in approval_status(out_dir)[0]
        ],
        "rendered_at": rendered_at or iso_instant(),
        "live": live,
        "has_preview": (out_dir / "preview.html").exists(),
        "rounds": rounds,
        "series_lock": shots_doc.get("series_lock") or {},
        "brand": brand,
        "generators": generators,
        "shots": shots,
        "media": media,
        "files": files,
        "warnings": warnings,
        "font_links": font_links(overlay_families) if web_fonts else [],
    }
    locks = read_locks(out_dir, shots_doc, shots, inline_images)
    data["locks"] = locks
    data["scenes"] = read_scenes(shots_doc, shots, {k["id"]: k["name"] for k in locks})
    long = {"locks": locks} if project.get("form") == "long" or data["scenes"] else None
    data["next"] = next_step(shots, [g["id"] for g in generators], rounds, media["items"], long)
    data["markdown"] = storyboard_markdown(data)
    return (data, warnings)


def with_nonce(template: str, nonce: str) -> str:
    """The template with its own scripts marked. Done before any words from a plan go in,
    so a script that came with a plan never carries the mark."""
    return template.replace("<script>", f'<script nonce="{nonce}">') if nonce else template


def page_policy(nonce: str, web_fonts: bool) -> str:
    """What a page from the live board may do: run its own marked scripts, load from the
    board and, unless told not to, from Google Fonts. No other site can show it in a frame."""
    css, fonts = (" https://fonts.googleapis.com", " https://fonts.gstatic.com") if web_fonts else ("", "")
    return (f"default-src 'self'; script-src 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'{css}; "
            f"font-src 'self' data:{fonts}; img-src 'self' data: blob:; media-src 'self' data: blob:; "
            "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def render(data: dict, nonce: str = "") -> str:
    template = with_nonce(TEMPLATE.read_text(encoding="utf-8"), nonce)
    # The blob sits inside a script element. Escaping "<" keeps any string in it from
    # closing that element, whatever a subject line or a prompt contains.
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    links = "".join(f'<link rel="stylesheet" href="{href}">\n' for href in data["font_links"])
    title = (
        str(data["project"]["title"])
        .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    return (
        template.replace("/*__SKETCH__*/", SKETCH_TEMPLATE.read_text(encoding="utf-8"))
        .replace("<!--__FONT_LINKS__-->", links)
        .replace("__TITLE__", title)
        .replace("/*__DATA__*/null", blob)
    )


# --------------------------------------------------------------------------
# Live board
# --------------------------------------------------------------------------

def tree_stamp(out_dir: Path) -> str:
    """Changes whenever a file the board reads is added, removed or rewritten."""
    parts = []
    for path in sorted(out_dir.rglob("*")):
        # export/ is what the board made, not what it reads, so it never causes a reload.
        if path.relative_to(out_dir).parts[0] == "export":
            continue
        if path.is_file() and path.name not in ("board.html", "preview.html") and not path.name.startswith("."):
            stat = path.stat()
            parts.append(f"{path.relative_to(out_dir)}:{stat.st_size}:{stat.st_mtime_ns}")
    import hashlib

    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def save_frame(out_dir: Path, shot_id: str, content_type: str, body: bytes) -> tuple[int, dict]:
    """
    Save a dropped frame to frames/round-N/shot_NN.ext.

    N is the round the shot is in. A frame the critic has already reviewed is never
    replaced: its hash is recorded in the critique, so a new image goes to the next
    round, which only exists once the forge has written revised prompts.
    """
    if not SHOT_ID_RE.match(shot_id):
        return (400, {"error": "not a shot id"})
    ext = {v: k for k, v in MIME.items() if k != "jpeg"}.get(content_type.split(";")[0].strip())
    if ext is None:
        return (415, {"error": "use a PNG, JPEG or WebP image"})
    if not body or len(body) > MAX_FRAME_BYTES:
        return (413, {"error": "image is empty or over 40 MB"})
    shots_doc, err = load_json(out_dir / "shots.json")
    # From here on the id is the plan's own copy. The one in the request only picks it.
    planned = None if err else next((s["id"] for s in (shots_doc or {}).get("shots", []) if s.get("id") == shot_id), None)
    if planned is None:
        return (404, {"error": f"{shot_id} is not in shots.json"})
    shot_id = planned

    prompt_rounds = [n for n, _ in round_dirs(out_dir, "prompts")]
    target = max(prompt_rounds + [1])
    # Use the newest round that has a prompt for this shot, so a shot that passed in
    # round 1 is not handed a round-2 frame nobody asked for.
    for round_no, directory in reversed(round_dirs(out_dir, "prompts")):
        if any(
            block["shot_id"] == shot_id
            for path in directory.glob("*.txt")
            for block in parse_prompt_file(path)["blocks"]
        ):
            target = round_no
            break
    else:
        # A run with no prompt file for this shot: the pictures come from outside. The
        # new frame goes to the round after the shot's newest review, unless that review
        # accepted it.
        reviews = [
            n for n, directory in round_dirs(out_dir, "critiques")
            if (directory / f"{shot_id}.critique.json").exists()
        ]
        if reviews:
            latest, err = load_json(
                out_dir / "critiques" / f"round-{max(reviews)}" / f"{shot_id}.critique.json")
            if not err and (latest or {}).get("verdict") == "ACCEPT":
                return (409, {
                    "error": f"The round {max(reviews)} frame for {shot_id} is accepted, so it "
                             "stays as it is."
                })
            target = max(reviews) + 1
    reviewed = out_dir / "critiques" / f"round-{target}" / f"{shot_id}.critique.json"
    if reviewed.exists():
        return (409, {
            "error": f"The round {target} frame for {shot_id} has been reviewed, so it "
                     "stays as it is. Ask Claude to revise the prompt, then drop the new "
                     f"frame for round {target + 1}."
        })
    directory = out_dir / "frames" / f"round-{target}"
    if not inside(out_dir, directory / "x"):
        return (409, {"error": f"frames/round-{target} is a link out of this folder, so nothing was written there."})
    directory.mkdir(parents=True, exist_ok=True)
    for stale in [directory / f"{shot_id}.{old}" for old in IMAGE_EXTS] + files_named(directory, shot_id, IMAGE_EXTS):
        if stale.exists() or stale.is_symlink():
            stale.unlink()
    path = directory / f"{shot_id}.{ext}"
    path.write_bytes(body)
    return (200, {"saved": str(path.relative_to(out_dir))})


NAMED_POSITIONS = ("center", "lower-third", "upper-third", "left-third", "right-third")


def move_overlay(out_dir: Path, overlay_id: str, position) -> tuple[int, dict]:
    """
    Save where an overlay was dragged to on the live board.

    Only the position changes. run.json's hash of text-overlays.json is brought up to
    date, because the board made the edit and would otherwise report its own change.
    """
    if not TEXT_ID_RE.match(overlay_id or ""):
        return (400, {"error": "not an overlay id"})
    if isinstance(position, dict):
        x, y = position.get("x"), position.get("y")
        numeric = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y))
        if not numeric or not (0 <= x <= 100 and 0 <= y <= 100):
            return (400, {"error": "x and y must be numbers from 0 to 100"})
        position = {"x": round(float(x), 1), "y": round(float(y), 1)}
    elif position not in NAMED_POSITIONS:
        return (400, {"error": "not a position"})
    path, run_path = out_dir / "text-overlays.json", out_dir / "run.json"
    for file in (path, run_path):
        if file.is_symlink() and not own_file(out_dir, file):
            return (409, {"error": f"{file.name} is a link out of this folder, so the text was not moved."})
    doc, err = load_json(path)
    if err or not isinstance(doc, dict):
        return (404, {"error": "text-overlays.json is not readable"})
    target = next((o for o in doc.get("overlays") or [] if isinstance(o, dict) and o.get("id") == overlay_id), None)
    if target is None:
        return (404, {"error": f"{overlay_id} is not in text-overlays.json"})
    target["position"] = position
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    run_doc, run_err = load_json(run_path)
    if not run_err and isinstance(run_doc, dict) and isinstance(run_doc.get("inputs"), dict) \
            and run_doc["inputs"].get("text_overlays_sha256"):
        run_doc["inputs"]["text_overlays_sha256"] = sha256_file(path)
        run_path.write_text(json.dumps(run_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return (200, {"saved": overlay_id, "position": position})


def client_preview(out_dir: Path, auto_print: bool, web_fonts: bool = True, nonce: str = "") -> str:
    """The client preview page for this folder, built now, for printing to PDF."""
    import importlib.util
    from types import SimpleNamespace

    spec = importlib.util.spec_from_file_location("shots_to_html", Path(__file__).with_name("shots-to-html.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    args = SimpleNamespace(inline_images=False, rendered_at=None, no_web_fonts=not web_fonts, out="preview.html")
    context, _ = module.build_context(out_dir, args)
    page = module.render(with_nonce(module.read_template("preview.html.tpl"), nonce), context)
    if auto_print:
        printer = with_nonce("<script>addEventListener('load',function(){setTimeout(function(){print()},500)})</script>", nonce)
        page = page.replace("</body>", printer + "</body>", 1)
    return page


def asked_file(root: Path, wanted: str) -> Path | None:
    """
    The run's own file a request names, or None.

    The request never becomes a path. It is compared, one folder at a time, with the names
    that are there, and only a name that is there is followed. Names match when they differ
    in capitals or in how an accent is stored, as they do on a Mac disk.
    """
    def plain(name: str) -> str:
        return unicodedata.normalize("NFC", name).casefold()

    here = root
    for part in [p for p in wanted.split("/") if p]:
        try:
            with os.scandir(here) as entries:
                there = [Path(e.path) for e in entries]
        except OSError:
            return None
        found = next((p for p in there if p.name == part), None) or next((p for p in there if plain(p.name) == plain(part)), None)
        if found is None:
            return None
        here = found
    return here if own_file(root, here) else None


def make_server(out_dir: Path, port: int, web_fonts: bool = True):
    """The live board's server, bound to this machine only, or None when no port is free."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, unquote, urlparse

    root = out_dir.resolve()

    class Handler(BaseHTTPRequestHandler):
        # A client that says it will send a body and then stops is dropped, not waited on.
        timeout = 60

        def log_message(self, *_):  # the terminal stays readable
            pass

        def guard(self) -> None:
            """What goes with every answer: take the type as given, never show it on another
            site, in a frame or as a picture, and do not tell other sites this address."""
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store")

        def send(self, status: int, body: bytes, kind: str, policy: str = "") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            if policy:
                self.send_header("Content-Security-Policy", policy)
            self.guard()
            self.end_headers()
            self.wfile.write(body)

        def addresses(self) -> tuple[str, str]:
            port = self.server.server_address[1]
            return (f"127.0.0.1:{port}", f"localhost:{port}")

        def allowed(self) -> bool:
            # The board answers only to its own address. A page on another site can point
            # its name at 127.0.0.1, but the browser still sends that name as Host, so
            # the request is refused before anything is read or written.
            return self.headers.get("Host", "") in self.addresses()

        def local(self) -> bool:
            # Only a page this server sent may write. A request from any other site
            # carries that site's Origin and is refused.
            origin = self.headers.get("Origin")
            return origin is None or origin in tuple(f"http://{a}" for a in self.addresses())

        def body_length(self) -> int:
            """The Content-Length, or -1 when it is missing its number or below zero."""
            text = (self.headers.get("Content-Length") or "0")
            return int(text) if text.isascii() and text.isdigit() and len(text) < 12 else -1

        def answer(self, handle) -> None:
            if not self.allowed():
                self.send(403, b'{"error":"refused"}', "application/json")
                return
            try:
                handle()
            except (Exception, SystemExit) as problem:
                # A broken file in the run folder. Say which in the terminal, and answer plainly.
                print(f"  board: {self.command} {self.path.split('?')[0]} failed: {str(problem).strip() or type(problem).__name__}",
                      file=sys.stderr)
                self.refuse(500, "the board could not be built. The terminal says why")

        def refuse(self, status: int, why: str) -> None:
            try:
                self.send(status, json.dumps({"error": why}).encode(), "application/json")
            except OSError:
                pass

        def do_GET(self):
            self.answer(self.get)

        def do_POST(self):
            self.answer(self.post)

        def other(self):
            # The board reads with GET and writes with POST. Nothing else is answered,
            # and the address check comes first for these too.
            self.answer(lambda: self.refuse(405, "the board answers GET and POST"))

        do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = other

        def get(self):
            url = urlparse(self.path)
            nonce = secrets.token_urlsafe(16)
            if url.path in ("/", "/board.html"):
                data, _ = build(root, live=True, web_fonts=web_fonts)
                self.send(200, render(data, nonce).encode("utf-8"), "text/html; charset=utf-8", page_policy(nonce, web_fonts))
                return
            if url.path in ("/__preview", "/preview.html"):
                if not (root / "shots.json").exists():
                    self.send(404, b"no plan yet", "text/plain")
                    return
                page = client_preview(root, "print" in parse_qs(url.query), web_fonts, nonce)
                self.send(200, page.encode("utf-8"), "text/html; charset=utf-8", page_policy(nonce, web_fonts))
                return
            if url.path == "/favicon.ico":  # browsers ask for one, and the board has none
                self.send(204, b"", "image/x-icon")
                return
            if url.path == "/__stamp":
                self.send(200, tree_stamp(root).encode(), "text/plain")
                return
            target = asked_file(root, unquote(url.path))
            if target is None:
                self.send(404, b"not found", "text/plain")
                return
            ext = target.suffix.lstrip(".").lower()
            kind = MIME.get(ext) or {
                "json": "application/json", "md": "text/plain; charset=utf-8",
                "txt": "text/plain; charset=utf-8", "html": "text/html; charset=utf-8",
                "jsonl": "text/plain; charset=utf-8", "zip": "application/zip",
                "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", **CLIP_MIME,
            }.get(ext, "application/octet-stream")
            self.send_file(target, kind)

        def send_file(self, target: Path, kind: str) -> None:
            """A file, or the byte range of it a video player asked for."""
            size = target.stat().st_size
            start, end = 0, size - 1
            ranged = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
            if ranged and size:
                first, last = ranged.groups()
                if first:
                    start, end = int(first), min(int(last), size - 1) if last else size - 1
                elif last:
                    start = max(size - int(last), 0)
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.guard()
                    self.end_headers()
                    return
            self.send_response(206 if ranged and size else 200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(end - start + 1 if size else 0))
            self.send_header("Accept-Ranges", "bytes")
            if kind.startswith("text/html"):
                # A page that sits in the run folder is not the board. It may run its own
                # script, but as a stranger: it cannot call the board's write endpoints.
                self.send_header("Content-Security-Policy", "sandbox allow-scripts allow-popups allow-modals")
            if ranged and size:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.guard()
            self.end_headers()
            with target.open("rb") as fh:
                fh.seek(start)
                left = end - start + 1 if size else 0
                while left > 0:
                    block = fh.read(min(1 << 20, left))
                    if not block:
                        break
                    try:
                        self.wfile.write(block)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    left -= len(block)

        def take_media(self, url) -> None:
            """Save a dropped photo or clip to media/inbox/ and list it."""
            import media as media_tool

            name = (parse_qs(url.query).get("name") or [""])[0]
            length = self.body_length()
            try:
                dest = media_tool.inbox_path(root, name)
                media_tool.own_folder(root, root / media_tool.MEDIA_DIR / "thumbs")
            except Stop as stop:
                self.send(409, json.dumps({"error": str(stop)}).encode(), "application/json")
                return
            if dest is None:
                self.send(415, b'{"error":"use a photo (PNG, JPEG, WebP, HEIC, TIFF) or a clip (MP4, MOV, M4V, WebM)"}', "application/json")
                return
            if length <= 0 or length > MAX_MEDIA_BYTES:
                self.send(413, b'{"error":"the file is empty or over 2 GB"}', "application/json")
                return
            left = length
            with dest.open("xb") as fh:  # a new file, never one that is there or a link to one
                while left > 0:
                    block = self.rfile.read(min(1 << 20, left))
                    if not block:
                        break
                    fh.write(block)
                    left -= len(block)
            if left:
                dest.unlink(missing_ok=True)
                self.send(400, b'{"error":"the upload stopped part way"}', "application/json")
                return
            _, new = media_tool.scan(dest.parent, root)
            listed = new[0]["id"] if new else "already listed"
            self.send(200, json.dumps({"saved": str(dest.relative_to(root)), "id": listed}).encode(), "application/json")

        def make_export(self, what: str) -> None:
            """Make the stills, the deck or the rough cut, and say where to download it."""
            import export as export_tool

            if what not in export_tool.WHAT:
                self.send(400, b'{"error":"export stills, deck, cut or edit"}', "application/json")
                return
            try:
                report = export_tool.export(root, [what], web_fonts=web_fonts)
            except export_tool.Stop as stop:
                self.send(409, json.dumps({"error": str(stop)}).encode(), "application/json")
                return
            made = report[what]
            path = Path(made.get("archive") or made["file"])
            payload = {"download": "/" + path.relative_to(root).as_posix(), "name": path.name,
                       "missing": made.get("missing") or [], "with_text": made.get("with_text", made.get("text", True))}
            self.send(200, json.dumps(payload).encode(), "application/json")

        def post(self):
            url = urlparse(self.path)
            if url.path == "/__media" and self.local():
                self.take_media(url)
                return
            if url.path == "/__export" and self.local():
                self.make_export((parse_qs(url.query).get("what") or [""])[0])
                return
            if url.path == "/__overlay" and self.local():
                length = max(self.body_length(), 0)
                try:
                    body = json.loads(self.rfile.read(min(length, 4096)) or b"{}")
                except ValueError:
                    body = {}
                status, payload = move_overlay(root, (parse_qs(url.query).get("id") or [""])[0], body.get("position") if isinstance(body, dict) else None)
                self.send(status, json.dumps(payload).encode(), "application/json")
                return
            if url.path != "/__frame" or not self.local():
                self.send(403, b'{"error":"refused"}', "application/json")
                return
            shot_id = (parse_qs(url.query).get("shot") or [""])[0]
            length = self.body_length()
            if length < 0:
                self.send(400, b'{"error":"bad request"}', "application/json")
                return
            if length > MAX_FRAME_BYTES:
                self.send(413, b'{"error":"image is over 40 MB"}', "application/json")
                return
            status, payload = save_frame(
                root, shot_id, self.headers.get("Content-Type", ""), self.rfile.read(length)
            )
            self.send(status, json.dumps(payload).encode(), "application/json")

    for candidate in range(port, port + 20):
        try:
            return ThreadingHTTPServer(("127.0.0.1", candidate), Handler)
        except OSError:
            continue
    return None


def serve(out_dir: Path, port: int, open_browser: bool, web_fonts: bool = True) -> int:
    server = make_server(out_dir, port, web_fonts)
    if server is None:
        print(f"ERROR: no free port between {port} and {port + 19}")
        return 1
    address = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"  live board at {address}")
    print("  it reloads when files in the folder change. Ctrl-C stops it.")
    if open_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    return 0


# --------------------------------------------------------------------------
# Selftest
# --------------------------------------------------------------------------

def script_parses(page: str) -> bool | None:
    """Whether the board's script is valid JavaScript. None when node is not installed.
    A stray bracket in the template leaves a blank page, and nothing else here opens it."""
    import shutil
    import subprocess
    import tempfile

    node = shutil.which("node")
    if not node:
        return None
    blocks = re.findall(r"<script(?![^>]*json)[^>]*>(.*?)</script[^>]*>", page, re.S | re.I)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as handle:
        handle.write(max(blocks, key=len) if blocks else "")
    try:
        return subprocess.run([node, "--check", handle.name], capture_output=True).returncode == 0
    finally:
        Path(handle.name).unlink(missing_ok=True)


def sketch_draws(specs: list) -> bool | None:
    """Whether the sketch code draws a panel for each spec. None when node is not installed."""
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        return None
    code = SKETCH_TEMPLATE.read_text(encoding="utf-8") + (
        "\nprocess.stdout.write(JSON.stringify(" + json.dumps(specs) + ".map(function (k) { return ShotSketch.svg(k); })));")
    run = subprocess.run([node, "-e", code], capture_output=True, text=True)
    if run.returncode:
        return False
    out = json.loads(run.stdout or "[]")
    return len(out) == len(specs) and all(x.startswith("<svg") and "<path" in x for x in out)


def upload_status(run_dir: Path, name: str, body: bytes) -> int:
    """What the live board answers when a photo is dropped on it."""
    import http.client
    import threading

    server = make_server(run_dir, 47340, web_fonts=False)
    if server is None:
        return 0
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("POST", f"/__media?name={name}", body, {"Origin": f"http://127.0.0.1:{port}"})
        return conn.getresponse().status
    finally:
        conn.close()
        server.shutdown()
        server.server_close()


def served_checks(run_dir: Path, links_fonts: bool) -> list[tuple[str, bool]]:
    """Start the live board on a spare port and ask it what it must refuse."""
    import http.client
    import threading

    (run_dir / ".env").write_text("FAL_KEY=not-a-key\n")
    (run_dir / "page.html").write_text("<p>a page that came with the folder</p>")
    server = make_server(run_dir, 47310, web_fonts=False)
    if server is None:
        return [("the live board starts for its own test", False)]
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method: str, path: str, headers: dict | None = None, body: bytes | None = None, raw_length: str | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True)
            sent = {"Host": f"127.0.0.1:{port}", **(headers or {})}
            if raw_length is not None:
                sent["Content-Length"] = raw_length
            elif body is not None:
                sent["Content-Length"] = str(len(body))
            for key, value in sent.items():
                conn.putheader(key, value)
            conn.endheaders(body if raw_length is None else None)
            reply = conn.getresponse()
            return reply.status, dict(reply.getheaders()), reply.read()
        finally:
            conn.close()

    try:
        home = ask("GET", "/")
        rebound = ask("GET", "/", {"Host": f"evil.test:{port}"})
        rebound_file = ask("GET", "/shots.json", {"Host": f"evil.test:{port}"})
        rebound_write = ask("POST", "/__export?what=stills", {"Host": f"evil.test:{port}", "Origin": f"http://evil.test:{port}"}, b"")
        cross_write = ask("POST", "/__export?what=nothing", {"Origin": "https://evil.test"}, b"")
        own_write = ask("POST", "/__export?what=nothing", {"Origin": f"http://127.0.0.1:{port}"}, b"")
        by_name = ask("GET", "/__stamp", {"Host": f"localhost:{port}"})
        hidden = ask("GET", "/.env")
        climbed = ask("GET", "/%2e%2e/%2e%2e/etc/hosts")
        nul = ask("GET", "/a%00b")
        odd = run_dir / "caf\u00e9 1"
        odd.mkdir()
        (odd / "Shot.TXT").write_text("here")
        if links_work(run_dir):
            (run_dir / "way-out").symlink_to(run_dir.resolve().parent)
        exact = ask("GET", "/caf%C3%A9%201/Shot.TXT")
        loose = ask("GET", "/cafe%CC%81%201/shot.txt")
        a_folder = ask("GET", "/caf%C3%A9%201/")
        by_link = ask("GET", f"/way-out/{run_dir.resolve().name}/.env")
        past_link = ask("GET", "/way-out/" + next((p.name for p in run_dir.resolve().parent.iterdir() if p.is_file()), "none"))
        print_view = ask("GET", "/__preview?print=1")
        bad_length = ask("POST", "/__frame?shot=shot_01", {"Content-Type": "image/png"}, raw_length="many")
        below_zero = ask("POST", "/__frame?shot=shot_01", {"Content-Type": "image/png"}, raw_length="-1")
        page = ask("GET", "/page.html")
        plan_file = run_dir / "shots.json"
        kept_plan = plan_file.read_text()
        plan_file.write_text("{ not json")
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            broken = ask("GET", "/")
        plan_file.write_text(kept_plan)
        head_elsewhere = ask("HEAD", "/", {"Host": f"evil.test:{port}"})
        put_own = ask("PUT", "/shots.json", body=b"{}")
        loose_length = ask("POST", "/__frame?shot=shot_01", {"Content-Type": "image/png"}, raw_length="+5")
        still_up = ask("GET", "/__stamp")
        ask_again = ask("GET", "/")
    finally:
        server.shutdown()
        server.server_close()
        (run_dir / ".env").unlink(missing_ok=True)
        (run_dir / "page.html").unlink(missing_ok=True)
        (run_dir / "way-out").unlink(missing_ok=True)
        if (run_dir / "caf\u00e9 1").is_dir():
            (run_dir / "caf\u00e9 1" / "Shot.TXT").unlink(missing_ok=True)
            (run_dir / "caf\u00e9 1").rmdir()

    def only_its_own_scripts(reply) -> bool:
        policy = reply[1].get("Content-Security-Policy", "")
        mark = re.search(r"script-src 'nonce-([\w-]{20,})';", policy)
        text = reply[2].decode("utf-8", "replace")
        opened = re.findall(r"<script(?![^>]*json)[^>]*>", text, re.I)
        return bool(mark and opened and all(tag == f'<script nonce="{mark.group(1)}">' for tag in opened)
                    and "frame-ancestors 'none'" in policy and reply[1].get("X-Frame-Options") == "DENY")

    return [
        ("the live board answers at its own address", home[0] == 200 and by_name[0] == 200),
        ("the live board links no web fonts when told not to, on a run whose board otherwise does",
         links_fonts and b"fonts.googleapis.com" not in home[2]),
        ("a request under another host name is refused, to read or to write",
         rebound[0] == 403 and rebound_file[0] == 403 and rebound_write[0] == 403),
        ("a write from another site is refused, and one from the board's own page is heard",
         cross_write[0] == 403 and own_write[0] == 400 and b"export stills" in own_write[2]),
        ("the live board serves no hidden file and nothing above the folder", hidden[0] == 404 and climbed[0] == 404),
        ("a file is found by the names in the folder, and a link out of it leads nowhere",
         exact[0] == 200 and exact[2] == b"here" and loose[0] == 200 and a_folder[0] == 404
         and by_link[0] == 404 and past_link[0] == 404),
        ("the board and the preview run only their own scripts, and no other site can frame them",
         only_its_own_scripts(home) and (print_view[0] == 200 and only_its_own_scripts(print_view))
         and page[1].get("X-Frame-Options") == "DENY" and exact[1].get("Cross-Origin-Resource-Policy") == "same-origin"
         and home[1].get("Content-Security-Policy") != ask_again[1].get("Content-Security-Policy")),
        ("a malformed path or length gets a plain refusal, and the board stays up",
         nul[0] == 404 and bad_length[0] == 400 and below_zero[0] == 400 and still_up[0] == 200
         and broken[0] == 500 and b"could not be built" in broken[2] and loose_length[0] == 400),
        ("every other kind of request is refused, under the board's own address or any other",
         head_elsewhere[0] == 403 and put_own[0] == 405),
        ("a page that sits in the folder is served as a stranger to the board",
         page[0] == 200 and "sandbox" in page[1].get("Content-Security-Policy", "") and page[1].get("X-Content-Type-Options") == "nosniff"),
    ]


def selftest() -> int:
    import shutil
    import tempfile

    worked = REPO_ROOT / "skills" / "visual-asset-critic" / "examples" / "worked-run"
    pinned = "2026-07-30T00:00:00Z"
    data, _ = build(worked, rendered_at=pinned)
    html_a = render(data)
    html_b = render(build(worked, rendered_at=pinned)[0])
    by_id = {s["id"]: s for s in data["shots"]}

    # a run that starts from the user's own photos and clips
    own_tmp = Path(tempfile.mkdtemp())
    own_dir = own_tmp / "own"
    (own_dir / "media" / "thumbs").mkdir(parents=True)
    (own_dir / "media" / "thumbs" / "m01.jpg").write_bytes(b"\xff\xd8x")
    (own_dir / "media" / "media.json").write_text(json.dumps({"items": [
        {"id": "m01", "name": "a.jpg", "kind": "photo", "thumbs": ["media/thumbs/m01.jpg"], "note": "the shop front", "shots": ["shot_01"]},
        {"id": "m02", "name": "b.mov", "kind": "clip", "thumbs": ["../../outside.jpg"], "note": None, "shots": []},
    ]}))
    own_empty, _ = build(own_dir, rendered_at=pinned)
    (own_dir / "shots.json").write_text(json.dumps({"project": {"title": "Own", "duration_s": 6, "aspect": "9:16"}, "shots": [
        {"id": "shot_01", "beat": "world", "start": 0, "end": 3, "subject": "front", "rationale": "r", "source": {"type": "own", "media": "m01"}},
        {"id": "shot_02", "beat": "hero", "start": 3, "end": 6, "subject": "join", "rationale": "r",
         "source": {"type": "generate", "why": "joins the two", "start": "shot_01", "end": "shot_03"}},
        {"id": "shot_03", "beat": "close", "start": 6, "end": 9, "subject": "gap", "rationale": "r", "source": {"type": "generate", "why": "nothing shows it"}},
    ]}))
    (own_dir / "frames" / "round-1").mkdir(parents=True)
    (own_dir / "frames" / "round-1" / "shot_01.jpg").write_bytes(b"\xff\xd8x")
    (own_dir / "clips" / "round-1").mkdir(parents=True)
    (own_dir / "clips" / "round-1" / "shot_02.mov").write_bytes(b"x")
    (own_dir / "prompts" / "round-1").mkdir(parents=True)
    (own_dir / "prompts" / "round-1" / "flux.txt").write_text("# shot_03 close\nA picture.\n")
    own, _ = build(own_dir, rendered_at=pinned)
    own_by = {s["id"]: s for s in own["shots"]}

    # a plan made on the user's own media: a pick reason, a measured flag, a missing picture and an optional, quoted bridge
    opt_dir = own_tmp / "optional"
    shutil.copytree(own_dir, opt_dir)
    shutil.rmtree(opt_dir / "clips")
    (opt_dir / "shots.json").write_text(json.dumps({"project": {"title": "Own", "duration_s": 3, "aspect": "9:16"}, "shots": [
        {"id": "shot_01", "beat": "world", "start": 0, "end": 3, "subject": "front", "rationale": "r",
         "source": {"type": "own", "media": "m01", "why": "The whole print is in frame.", "considered": ["m02", 7]},
         "flags": [{"level": "weak", "kind": "resolution", "short": "720p clip", "note": "Enlarged 2.7x."}, {"level": "bogus", "note": "x"}]},
        {"id": "shot_02", "beat": "world", "start": 3, "end": 3, "subject": "a worn shot", "rationale": "r", "optional": True,
         "source": {"type": "missing", "why": "Nobody wears it yet.", "fill": "shoot"}},
        {"id": "shot_03", "beat": "world", "start": 3, "end": 3, "subject": "bridge", "rationale": "r", "optional": True,
         "source": {"type": "generate", "model": "kling", "why": "A jump in scale.", "start": "shot_01", "end": "shot_01",
                    "quote": {"status": "not run", "usd": 0.42, "units": 5, "endpoint": "fal-ai/kling"}}},
    ]}))
    (opt_dir / "critiques" / "round-1").mkdir(parents=True)
    (opt_dir / "critiques" / "round-1" / "shot_01.critique.json").write_text(json.dumps({"verdict": "ACCEPT", "shot_id": "shot_01", "round": 1}))
    opt, _ = build(opt_dir, rendered_at=pinned)
    opt_by = {s["id"]: s for s in opt["shots"]}
    opt_html = render(opt)
    (opt_dir / "critiques" / "round-1" / "shot_01.critique.json").write_text(json.dumps({"verdict": "REVISE", "shot_id": "shot_01", "round": 1}))
    own_revise, _ = build(opt_dir, rendered_at=pinned)
    (own_tmp / "nothing").mkdir()
    live_empty, _ = build(own_tmp / "nothing", live=True)

    with tempfile.TemporaryDirectory() as tmp:
        bare = Path(tmp) / "bare"
        bare.mkdir()
        for name in ("shots.json", "text-overlays.json", "brand-lock.snapshot.md"):
            shutil.copy(worked / name, bare / name)
        bare_data, _ = build(bare, rendered_at=pinned)

        hostile = Path(tmp) / "hostile"
        shutil.copytree(worked, hostile)
        doc = json.loads((hostile / "shots.json").read_text())
        doc["shots"][0]["subject"] = "</script><script>alert(1)</script>"
        (hostile / "shots.json").write_text(json.dumps(doc))
        hostile_html = render(build(hostile, rendered_at=pinned)[0])

        drop = Path(tmp) / "drop"
        shutil.copytree(worked, drop)
        png = (worked / "frames" / "round-1" / "shot_01.png").read_bytes()
        reviewed = save_frame(drop, "shot_02", "image/png", png)
        outside = save_frame(drop, "../shot_01", "image/png", png)
        wrong_type = save_frame(drop, "shot_01", "text/html", b"<html>")
        shutil.rmtree(drop / "critiques")
        fresh = save_frame(drop, "shot_02", "image/jpeg", png)

        # A run with no prompt files: a new frame for a shot sent back goes to the next round.
        outside_run = Path(tmp) / "no-prompts"
        shutil.copytree(worked, outside_run)
        shutil.rmtree(outside_run / "prompts")
        last = max(n for n, d in round_dirs(outside_run, "critiques") if (d / "shot_02.critique.json").exists())
        crit = outside_run / "critiques" / f"round-{last}" / "shot_02.critique.json"
        crit_doc = json.loads(crit.read_text())
        kept = save_frame(outside_run, "shot_02", "image/png", png) if crit_doc.get("verdict") == "ACCEPT" else (409, {})
        crit_doc["verdict"] = "REVISE"
        crit.write_text(json.dumps(crit_doc))
        next_round = save_frame(outside_run, "shot_02", "image/png", png)
        no_prompt_ok = (kept[0] == 409 and next_round[0] == 200
                   and (outside_run / "frames" / f"round-{last + 1}" / "shot_02.png").exists())

        edited = Path(tmp) / "edited"
        shutil.copytree(worked, edited)
        with (edited / "shots.json").open("a") as handle:
            handle.write("\n")
        edited_files = {f["path"]: f["state"] for f in build(edited, rendered_at=pinned)[0]["files"]}

    parses = script_parses(html_a)
    sketches = [s["sketch"] for s in bare_data["shots"]] + [opt_by["shot_02"]["sketch"], opt_by["shot_03"]["sketch"]]
    draws = sketch_draws([k for k in sketches if k])
    # a long piece, planned in scenes: the bundled example, then pictures added step by step
    long_src = REPO_ROOT / "skills" / "long-form-architect" / "examples" / "the-orchard-three-scenes"
    long_dir = own_tmp / "long"
    # the plan only: the example ships its pictures and reviews, and this test adds its own
    shutil.copytree(long_src, long_dir, ignore=shutil.ignore_patterns("locks", "frames", "critiques"))
    long_plan, _ = build(long_dir, rendered_at=pinned)
    long_by = {s["id"]: s for s in long_plan["shots"]}
    long_html = render(long_plan)
    (long_dir / "locks").mkdir()
    for lock in long_plan["locks"]:
        if lock["kind"] != "look":
            (long_dir / "locks" / f"{lock['id']}.png").write_bytes(b"\x89PNGx")
    long_locked, _ = build(long_dir, rendered_at=pinned)
    # sketch first: every shot sketched, checked, the misses remade, then the frames
    long_sk = own_tmp / "long-sketched"
    shutil.copytree(long_dir, long_sk)
    (long_sk / "sketches" / "round-1").mkdir(parents=True)
    for s_ in long_plan["shots"]:
        (long_sk / "sketches" / "round-1" / f"{s_['id']}.png").write_bytes(b"\x89PNGx")
    sk_unchecked, _ = build(long_sk, rendered_at=pinned)
    (long_sk / "critiques" / "sketches" / "round-1").mkdir(parents=True)
    for s_ in long_plan["shots"]:
        miss = s_["id"] in ("shot_002", "shot_007")
        (long_sk / "critiques" / "sketches" / "round-1" / f"{s_['id']}.critique.json").write_text(json.dumps({
            "shot_id": s_["id"], "round": 1, "verdict": "REVISE" if miss else "ACCEPT",
            "issues": [{"layer": "Continuity", "severity": "blocking", "note": "Drawn twice.", "fix_type": "prompt-level", "fix": "Say how many."}] if miss else []}))
    sk_checked, _ = build(long_sk, rendered_at=pinned)
    sk_checked_by = {s_["id"]: s_ for s_ in sk_checked["shots"]}
    sk_html = render(sk_checked)
    (long_sk / "sketches" / "round-2").mkdir()
    (long_sk / "critiques" / "sketches" / "round-2").mkdir()
    for sid in ("shot_002", "shot_007"):
        (long_sk / "sketches" / "round-2" / f"{sid}.png").write_bytes(b"\x89PNGx")
        (long_sk / "critiques" / "sketches" / "round-2" / f"{sid}.critique.json").write_text(json.dumps({"shot_id": sid, "round": 2, "verdict": "ACCEPT"}))
    sk_approved, _ = build(long_sk, rendered_at=pinned)
    sk_approved_files = {f["path"] for f in sk_approved["files"]}
    (long_sk / "sketches" / "round-1" / "shot_003.png").unlink()
    (long_sk / "sketches" / "round-1" / "shot_003.png").symlink_to(own_tmp / "outside-sketch.png")
    (own_tmp / "outside-sketch.png").write_bytes(b"\x89PNGx")
    (own_tmp / "outside-round").mkdir()
    (own_tmp / "outside-round" / "shot_004.png").write_bytes(b"\x89PNGx")
    (long_sk / "sketches" / "round-3").symlink_to(own_tmp / "outside-round")
    # a check that is hidden, or a link out of the folder, is not this run's check
    (long_sk / "critiques" / "sketches" / "round-1" / ".planted.critique.json").write_text(json.dumps({
        "shot_id": "shot_005", "round": 1, "verdict": "REVISE", "issues": [{"note": "HIDDEN-NOTE"}]}))
    (own_tmp / "outside-check.json").write_text(json.dumps({"shot_id": "shot_006", "round": 1, "verdict": "REVISE", "issues": [{"note": "OUTSIDE-NOTE"}]}))
    (long_sk / "critiques" / "sketches" / "round-1" / "shot_006b.critique.json").symlink_to(own_tmp / "outside-check.json")
    sk_linked, _ = build(long_sk, rendered_at=pinned)
    sk_linked_by = {s_["id"]: s_ for s_ in sk_linked["shots"]}
    (long_dir / "frames" / "round-1").mkdir(parents=True)
    for shot_id in ("shot_013", "shot_014"):
        (long_dir / "frames" / "round-1" / f"{shot_id}.png").write_bytes(b"\x89PNGx")
    long_mastered, _ = build(long_dir, rendered_at=pinned)
    (long_dir / "frames" / "round-1" / "shot_009.png").write_bytes(b"\x89PNGx")
    long_made, _ = build(long_dir, rendered_at=pinned)
    outside_doc = json.loads((long_dir / "shots.json").read_text())
    outside_doc["locks"][1]["image"] = "../../outside.png"
    (own_tmp / "outside.png").write_bytes(b"\x89PNGx")
    (long_dir / "locks" / "lock_mara.png").unlink()
    (long_dir / "shots.json").write_text(json.dumps(outside_doc))
    long_outside, _ = build(long_dir, rendered_at=pinned)
    # a plan that points its brand lock at a file outside the run folder
    (own_tmp / "private.md").write_text("**Brand:** not yours\nSECRET-TEXT\n")
    stray_doc = dict(outside_doc, brand_lock_ref="../../private.md")
    (long_dir / "shots.json").write_text(json.dumps(stray_doc))
    stray, stray_warn = build(long_dir, rendered_at=pinned)
    stray_html = render(stray)
    (long_dir / "shots.json").write_text(json.dumps(outside_doc))
    # the live board, asked the way a browser, another site and a broken client would ask
    served_dir = own_tmp / "served"
    shutil.copytree(worked, served_dir)
    served = served_checks(served_dir, links_fonts='href="https://fonts.googleapis.com/' in html_a)
    # an overlay whose id is a path is not an overlay
    odd_ov = json.loads((served_dir / "text-overlays.json").read_text())
    odd_ov["overlays"].append(dict(odd_ov["overlays"][0], id="../../x"))
    (served_dir / "text-overlays.json").write_text(json.dumps(odd_ov))
    odd_plan = json.loads((served_dir / "shots.json").read_text())
    odd_plan["shots"][0]["on_screen_text"] = ["../../x"]
    (served_dir / "shots.json").write_text(json.dumps(odd_plan))
    odd_board, odd_warn = build(served_dir, rendered_at=pinned)
    # a plan that names a hidden file in the folder as its brand lock
    (served_dir / ".env").write_text("FAL_KEY=SECRET-IN-ENV\n")
    hidden_plan = dict(odd_plan, brand_lock_ref=".env")
    (served_dir / "shots.json").write_text(json.dumps(hidden_plan))
    hidden_html = render(build(served_dir, inline_images=True, rendered_at=pinned)[0])
    (served_dir / "shots.json").write_text(json.dumps(odd_plan))
    (served_dir / ".cache").mkdir()
    (served_dir / ".cache" / "shot_01.png").write_bytes(b"\x89PNGx")
    hidden_rule = (not own_file(served_dir, served_dir / ".env") and not own_file(served_dir, served_dir / ".cache" / "shot_01.png")
                   and own_file(served_dir, served_dir / "shots.json") and not own_file(served_dir, served_dir / "frames"))
    shutil.rmtree(served_dir / ".cache")
    (served_dir / ".env").unlink()
    # a round folder that is a link out, a thumb that is an address, a critique that points at a device
    (own_tmp / "elsewhere").mkdir()
    (own_tmp / "elsewhere" / "private-notes.txt").write_text("PRIVATE-FILE-NAME")
    listed_ok = True
    try:
        (served_dir / "frames" / "round-7").symlink_to(own_tmp / "elsewhere", target_is_directory=True)
        (served_dir / "prompts" / "round-7").symlink_to(own_tmp / "elsewhere", target_is_directory=True)
        linked_board = build(served_dir, rendered_at=pinned)[0]
        listed_ok = "private-notes" not in json.dumps(linked_board) and not any(n == 7 for n, _ in round_dirs(served_dir, "frames"))
        (served_dir / "frames" / "round-7").unlink()
        (served_dir / "prompts" / "round-7").unlink()
    except OSError:
        pass  # no links on this system
    (served_dir / "media" / "thumbs").mkdir(parents=True, exist_ok=True)
    (served_dir / "http:" / "evil.test").mkdir(parents=True)
    (served_dir / "http:" / "evil.test" / "x.png").write_bytes(b"\x89PNGx")
    (served_dir / "media" / "media.json").write_text(json.dumps({"version": 1, "sources": [], "items": [
        {"id": "m01", "name": "a.png", "kind": "photo", "thumbs": ["http://evil.test/x.png", ".env", "shots.json"]}]}))
    thumbs_seen = build(served_dir, rendered_at=pinned)[0]["media"]["items"][0].get("thumbs")
    shutil.rmtree(served_dir / "http:")
    (served_dir / "media" / "media.json").unlink()
    crit = next((served_dir / "critiques").rglob("*.critique.json"))
    crit_doc = json.loads(crit.read_text())
    crit_kept = crit.read_text()
    crit_doc.update(image_ref="/dev/zero", image_sha256="0" * 64)
    crit.write_text(json.dumps(crit_doc))
    device_board = build(served_dir, rendered_at=pinned)[0]   # must return, not read the device forever
    crit.write_text(crit_kept)
    # a frame that is a link out of the folder is shown, never embedded
    (own_tmp / "outside-frame.png").write_bytes(b"\x89PNG-OUTSIDE-BYTES")
    link_frame = served_dir / "frames" / "round-1" / "shot_01.png"
    link_ok = True
    try:
        link_frame.unlink()
        link_frame.symlink_to(own_tmp / "outside-frame.png")
        link_html = render(build(served_dir, inline_images=True, rendered_at=pinned)[0])
        link_ok = base64.b64encode(b"\x89PNG-OUTSIDE-BYTES").decode() not in link_html
    except OSError:
        pass  # no links on this system
    # links planted where the live board writes
    planted_ok = page_ok = True
    if links_work(own_tmp):
        away = own_tmp / "away"
        away.mkdir()
        kept_files = {}
        for name in ("text-overlays.json", "run.json", "board.html"):
            (away / name).write_text((worked / name).read_text() if (worked / name).exists() else "KEEP")
            kept_files[name] = (away / name).read_text()
        overlay_id = json.loads((worked / "text-overlays.json").read_text())["overlays"][0]["id"]
        for name in ("text-overlays.json", "run.json"):
            moved = own_tmp / f"moved-{name}"
            shutil.copytree(worked, moved)
            (moved / name).unlink()
            (moved / name).symlink_to(away / name)
            before = (moved / "text-overlays.json").read_text()
            planted_ok = planted_ok and move_overlay(moved, overlay_id, "center")[0] == 409 and (moved / "text-overlays.json").read_text() == before
        dropped = own_tmp / "dropped"
        shutil.copytree(worked, dropped)
        shutil.rmtree(dropped / "frames")
        shutil.rmtree(dropped / "critiques")
        (dropped / "frames").symlink_to(away, target_is_directory=True)
        planted_ok = planted_ok and save_frame(dropped, "shot_01", "image/png", b"\x89PNGx")[0] == 409
        (dropped / "media").symlink_to(away, target_is_directory=True)
        planted_ok = planted_ok and upload_status(dropped, "a.png", b"\x89PNG\r\n\x1a\nx") == 409
        (dropped / "board.html").unlink(missing_ok=True)
        (dropped / "board.html").symlink_to(away / "board.html")
        page_ok = own_page(dropped, "board.html") == dropped / "board.html" and not (dropped / "board.html").is_symlink()
        planted_ok = planted_ok and {p.name: p.read_text() for p in away.iterdir()} == kept_files
    # a check that recorded what the frame was held against
    (long_dir / "critiques" / "round-1").mkdir(parents=True)
    (long_dir / "critiques" / "round-1" / "shot_013.critique.json").write_text(json.dumps({
        "verdict": "REVISE", "shot_id": "shot_013", "round": 1, "issues": [], "compared_to": [
            {"kind": "lock", "id": "lock_tomas", "image_ref": "locks/lock_tomas.png",
             "image_sha256": sha256_file(long_dir / "locks" / "lock_tomas.png"), "holds": False, "note": "a full beard"},
            {"kind": "lock", "id": "lock_farm", "image_ref": "locks/lock_farm.png", "image_sha256": "0" * 64, "holds": True},
            {"kind": "lock", "id": "lock_mara", "image_ref": "locks/lock_mara.png", "image_sha256": "0" * 64, "holds": True},
        ]}))
    long_compared = {s["id"]: s for s in build(long_dir, rendered_at=pinned)[0]["shots"]}["shot_013"]["critiques"][-1]["compared"]

    checks = [
        ("the board's script parses" + ("" if parses is not None else " (skipped: node is not installed)"), parses is not False),
        ("two renders with a pinned timestamp are identical", html_a == html_b),
        ("reads every shot", len(data["shots"]) == 2),
        ("a long check says what the frame was held against, by name, and whether each picture is still the one reviewed",
         [(c["name"], c["holds"], c["changed"]) for c in long_compared]
         == [("Tomas", False, False), ("The farm", True, True), ("Mara", True, "missing")]),
        ("a shot accepted in round 1 is accept", by_id["shot_01"]["status"] == "accept"),
        ("a shot revised and passed in round 2 is accept", by_id["shot_02"]["status"] == "accept"),
        ("keeps both rounds of a revised shot's frames", len(by_id["shot_02"]["frames"]) == 2),
        ("keeps both rounds of its critiques", [c["verdict"] for c in by_id["shot_02"]["critiques"]] == ["REVISE", "ACCEPT"]),
        ("reads the revision prompt and its fix lines",
         by_id["shot_02"]["prompts"]["flux"][-1]["revised"] and len(by_id["shot_02"]["prompts"]["flux"][-1]["fixes"]) == 2),
        ("a prompt body carries no comment line",
         all(not line.startswith("#") for runs in by_id["shot_01"]["prompts"].values() for p in runs for line in p["body"].splitlines())),
        ("names the generator from the capability matrix", data["generators"][0]["name"] == "Flux"),
        ("files that match run.json are marked match",
         {f["path"]: f["state"] for f in data["files"]}["shots.json"] == "match"),
        ("a file edited after the run is marked changed", edited_files["shots.json"] == "changed"),
        ("a storyboard with no run.json, prompts or frames still builds",
         [s["status"] for s in bare_data["shots"]] == ["plan", "plan"]),
        ("and its next step is to write prompts", bare_data["next"]["title"] == "Write the prompts"),
        ("a finished run says so", data["next"]["title"] == "Every shot is accepted"),
        ("the Markdown copy names every shot",
         all(s["id"] in data["markdown"] for s in data["shots"])),
        ("a subject cannot close the data element",
         "</script><script>alert(1)" not in hostile_html),
        ("a reviewed frame is never replaced", reviewed[0] == 409),
        ("a shot id cannot leave the frames folder", outside[0] == 400),
        ("only images are saved", wrong_type[0] == 415),
        ("a dropped frame is saved to the shot's round", fresh == (200, {"saved": "frames/round-2/shot_02.jpg"})),
        ("carries no unfilled placeholder", "__TITLE__" not in html_a and "/*__DATA__*/" not in html_a),
        ("a folder with only your media builds a board", own_empty["shots"] == [] and len(own_empty["media"]["items"]) == 2),
        ("and its next step is to plan from it", own_empty["next"]["title"] == "Plan from this media"),
        ("a shot says when its picture is your own", own_by["shot_01"]["source"] == {"type": "own", "media": "m01"}),
        ("a gap is the next step once your media is placed", own["next"]["title"] == "Fill the gaps"),
        ("a bridge with a clip and no still counts as made", own_by["shot_02"]["status"] == "check"),
        ("the Markdown copy says which shots are yours", "the user's own media m01" in own["markdown"]),
        ("a thumbnail path cannot leave the folder", own["media"]["items"][1]["thumbs"] == []),
        ("a pick keeps its reason and only the ids it weighed", opt_by["shot_01"]["source"].get("why") == "The whole print is in frame."
         and opt_by["shot_01"]["source"].get("considered") == ["m02"]),
        ("a flag keeps its level and note; an unknown level is dropped", [f["level"] for f in opt_by["shot_01"]["flags"]] == ["weak"]),
        ("a missing picture is its own status, not work for a generator", opt_by["shot_02"]["status"] == "missing"),
        ("an optional bridge that was not made reads optional", opt_by["shot_03"]["status"] == "optional"),
        ("a quoted bridge with its clip reads made, not run",
         (lambda sh: (made_after_quote(sh), sh["source"]["quote"]["status"] == "approved and made" and sh["flags"][0]["short"] == "generated after approval")[1])(
             {"source": {"type": "generate", "quote": {"status": "not run", "usd": 0.42}}, "clips": [{"path": "clips/round-1/shot_03.mp4"}],
              "flags": [{"level": "optional", "kind": "bridge", "short": "optional, not run", "note": "Optional generated transition. Not run."}]})),
        ("its quote is carried, and says nothing was run", opt_by["shot_03"]["source"]["quote"] == {"status": "not run", "endpoint": "fal-ai/kling", "usd": 0.42, "units": 5.0}),
        ("optional shots do not hold back an accepted plan", opt["next"]["title"] == "Every shot is accepted" and "1 missing picture to shoot" in opt["next"]["body"]),
        ("the Markdown copy carries the pick reason, the flag and the quote",
         all(x in opt["markdown"] for x in ("Why this pick: The whole print", "Flag (weak): Enlarged 2.7x.", "Quote: $0.42, not run"))),
        ("the board with optional shots still parses", script_parses(opt_html) is not False),
        ("your own media sent back asks for another take, not new prompts", own_revise["next"]["title"] == "Choose another take"),
        ("an empty folder still serves a live board", live_empty["next"]["title"] == "Add your photos and clips"),
        ("and its start page offers a long piece too", any("trailer" in a["say"] for a in live_empty["next"].get("also", []))),
        ("a long piece carries its scenes, each with its shots", [len(sc["shots"]) for sc in long_plan["scenes"]] == [2, 10, 2]),
        ("a shot to film is its own status and needs no prompt", long_by["shot_003"]["status"] == "shoot" and long_by["shot_009"]["status"] == "plan"),
        ("a long piece starts with the lock pictures, not the prompts", long_plan["next"]["title"] == "Make the lock pictures"),
        ("and offers to turn the sketches of shots to film into frames", "sketches" in long_plan["next"]["also"][0]["say"]),
        ("the look is a lock with no picture to make", "The look" not in long_plan["next"]["body"]),
        ("a lock's picture is found by its name in locks/", all(k["picture"] for k in long_locked["locks"] if k["kind"] != "look")),
        ("with the locks pictured, sketching every shot comes next", long_locked["next"]["title"] == "Sketch every shot"
         and "14 shots" in long_locked["next"]["body"]),
        ("and the sketches can be skipped for the scene masters", "masters" in long_locked["next"]["also"][-1]["say"]),
        ("sketched and not checked: check the sketches", sk_unchecked["next"]["title"] == "Check the sketches"
         and all(s_["sketch_status"] == "check" for s_ in sk_unchecked["shots"])),
        ("a sketch takes the place of the drawn panel", all(s_["sketch"] is None and s_["sketches"] for s_ in sk_unchecked["shots"])),
        ("the sketches that missed are named, in order, and only those are remade",
         sk_checked["next"]["title"] == "Remake the sketches that missed"
         and "2 sketches to remake: shot_002, shot_007." in sk_checked["next"]["body"]),
        ("a sketch's check is read from critiques/sketches, apart from the frames' checks",
         sk_checked_by["shot_002"]["sketch_status"] == "revise" and sk_checked_by["shot_002"]["sketch_reviews"][0]["issues"][0]["note"] == "Drawn twice."
         and sk_checked_by["shot_002"]["critiques"] == [] and sk_checked_by["shot_001"]["sketch_status"] == "accept"),
        ("the board with sketches still parses", script_parses(sk_html) is not False),
        ("every sketch approved: the frames are made from them", sk_approved["next"]["title"] == "Make the frames from the sketches"
         and "14 shots to make" in sk_approved["next"]["body"]),
        ("the newest sketch round is the one that counts", {s_["id"]: s_ for s_ in sk_approved["shots"]}["shot_002"]["sketches"][-1]["round"] == 2),
        ("the sketches and their checks are in the file list",
         {"sketches/round-1/shot_001.png", "sketches/round-2/shot_002.png", "critiques/sketches/round-2/shot_002.critique.json"} <= sk_approved_files),
        ("a sketch that is a link out of the run folder is not this run's sketch", sk_linked_by["shot_003"]["sketches"] == []),
        ("a sketch round folder that is a link out of the run folder is not read", [k["round"] for k in sk_linked_by["shot_004"]["sketches"]] == [1]),
        ("a hidden check, or one that links out of the folder, is not read",
         "HIDDEN-NOTE" not in json.dumps(sk_linked) and "OUTSIDE-NOTE" not in json.dumps(sk_linked)
         and sk_linked_by["shot_005"]["sketch_status"] == "accept" and sk_linked_by["shot_006"]["sketch_status"] == "accept"),
        ("with the masters made, the rest of the shots come next", long_mastered["next"]["title"] == "Make the rest of the shots"),
        ("with every generated shot made, the check takes over", long_made["next"]["title"] == "Check the frames"),
        ("a brand lock outside the run folder is never read, and the board says so",
         stray["brand"]["found"] is False and "SECRET-TEXT" not in stray_html and any("outside this folder" in w for w in stray_warn)),
        *served,
        ("an overlay whose id is a path is dropped, and the board says the shot's overlay is missing",
         all(o["id"] != "../../x" for sh in odd_board["shots"] for o in sh["overlays"]) and any("../../x" in w for w in odd_warn)),
        ("a frame that is a link out of the run folder is never embedded in a portable board", link_ok),
        ("a dropped file or a moved line of text is never written through a link out of the run folder", planted_ok),
        ("a page saved under a planted link replaces the link", page_ok),
        ("a hidden file such as .env is never taken as the brand lock", "SECRET-IN-ENV" not in hidden_html),
        ("a hidden file, a file in a hidden folder and a folder are never a run's own file", hidden_rule),
        ("a round folder that is a link out of the run folder is not a round, and its files are not listed", listed_ok),
        ("a thumb that is an address, a hidden file or not a picture is left out", thumbs_seen == []),
        ("a critique that points outside the folder is reported missing, and nothing outside is read",
         any(c.get("image_ok") == "missing" for sh in device_board["shots"] for c in sh.get("critiques") or [])),
        ("a lock picture outside the run folder is never read", next(k for k in long_outside["locks"] if k["id"] == "lock_mara")["picture"] is None),
        ("a shot carries its camera position, lens, locks and line",
         long_by["shot_007"]["setup"] == "single" and long_by["shot_007"]["lens_mm"] == 85 and long_by["shot_007"]["speech"]["on_camera"] is True),
        ("the long board parses", script_parses(long_html) is not False),
        ("a long shot keeps its drawing once it has a frame, to show the plan beside the picture",
         next(s for s in long_made["shots"] if s["id"] == "shot_013").get("drawing") is not None
         and next(s for s in long_made["shots"] if s["id"] == "shot_013")["sketch"] is None
         and "drawing" not in next(s for s in long_made["shots"] if s["id"] == "shot_003")),
        ("a shot with no frame gets a sketch, drawn from its plan",
         all(s["sketch"] and s["sketch"]["label"] == "Sketch" and s["sketch"]["framing"] == s["framing"] for s in bare_data["shots"])),
        ("a shot with a frame gets no sketch", all(s["sketch"] is None for s in data["shots"]) and opt_by["shot_01"]["sketch"] is None),
        ("a bridge with a clip and no still gets no sketch", own_by["shot_02"]["sketch"] is None),
        ("a missing shot's sketch says To shoot", (opt_by["shot_02"]["sketch"] or {}).get("label") == "To shoot"),
        ("an optional bridge's sketch says Transition, between the shots it joins",
         (opt_by["shot_03"]["sketch"] or {}).get("label") == "Transition" and opt_by["shot_03"]["sketch"]["bridge"] is True),
        ("with no prompt files, a new frame for a shot sent back goes to the next round", no_prompt_ok),
        ("the sketch code is in the page, filled in", "var ShotSketch" in html_a and "/*__SKETCH__*/" not in html_a),
        ("the sketch code draws a panel for every sketch" + ("" if draws is not None else " (skipped: node is not installed)"), draws is not False),
    ]
    ok = True
    shutil.rmtree(own_tmp, ignore_errors=True)
    for label, passed in checks:
        print(f"  {'ok  ' if passed else 'FAIL'}  selftest: {label}")
        ok = ok and passed
    print()
    print("Selftest passed." if ok else "Selftest FAILED.")
    return 0 if ok else 1


def main() -> int:
    p = argparse.ArgumentParser(description="Render a shotkit output folder into board.html.")
    p.add_argument("output_dir", nargs="?", type=Path, help="Folder that holds shots.json")
    p.add_argument("--out", default="board.html", help="Output filename, relative to output_dir")
    p.add_argument("--open", action="store_true", help="Open the board in a browser")
    p.add_argument("--serve", action="store_true", help="Serve a live board on localhost")
    p.add_argument("--port", type=int, default=4173, help="Port for --serve (default 4173)")
    p.add_argument("--inline-images", action="store_true", help="Embed frames so the file is portable on its own")
    p.add_argument("--no-web-fonts", action="store_true", help="Do not link overlay fonts from Google Fonts")
    p.add_argument("--rendered-at", help="Pin the render timestamp (UTC ISO-8601)")
    p.add_argument("--selftest", action="store_true", help="Prove the board's guarantees")
    p.add_argument("--example", action="store_true", help="Open the board of the bundled finished run")
    args = p.parse_args()

    if args.selftest:
        return selftest()
    if args.example:
        if not (EXAMPLE_DIR / "shots.json").exists():
            print(f"ERROR: the example run is not at {EXAMPLE_DIR}")
            return 1
        args.output_dir, args.open = EXAMPLE_DIR, True
    if args.output_dir is None:
        p.error("output_dir is required unless --selftest is given")
    out_dir: Path = args.output_dir
    if not (out_dir / "shots.json").exists():
        has_media = (out_dir / "media" / "media.json").exists()
        if args.serve and not has_media:
            # Nothing here yet: a live board to drop photos and clips on.
            out_dir.mkdir(parents=True, exist_ok=True)
            print(f"  no plan in {out_dir} yet. Drop your photos and clips on the page.")
            return serve(out_dir, args.port, args.open, not args.no_web_fonts)
        if not has_media:
            print(f"ERROR: shots.json not found in {out_dir}. To start from your own "
                  f"photos and clips: sk board {out_dir} --serve --open")
            return 1

    data, warnings = build(
        out_dir, inline_images=args.inline_images, rendered_at=args.rendered_at,
        web_fonts=not args.no_web_fonts,
    )
    try:
        out_path = own_page(out_dir, args.out)
    except Stop as stop:
        print(f"ERROR: {stop}")
        return 1
    out_path.write_text(render(data), encoding="utf-8")
    print(f"  wrote {out_path}")
    for warn in warnings:
        print(f"  warn  {warn}")
    counts = {}
    for shot in data["shots"]:
        counts[shot["status"]] = counts.get(shot["status"], 0) + 1
    summary = ", ".join(f"{n} {k}" for k, n in counts.items()) or f"{len(data['media']['items'])} of your own files, no plan yet"
    print(f"  {summary}. Next: {data['next']['title']}.")
    if args.serve:
        return serve(out_dir, args.port, args.open, not args.no_web_fonts)
    if args.open:
        webbrowser.open(out_path.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
