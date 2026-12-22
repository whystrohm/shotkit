#!/usr/bin/env python3
"""
Shared helpers for the shotkit tools. Standard library only.

Everything here exists because more than one tool needs it. Hashing, brand-lock
parsing, and the capability-id list were duplicated or absent before; keeping one
copy is what stops the tools from disagreeing about what a brand-lock palette is
or which generator ids are real.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent

# The folder the tools sit in. In a repo clone that is the repo root. After
# ./install.sh it is ~/.claude/ (or ./.claude/ for a project install), where the
# tools live in shotkit-tools/, the skills in skills/, and the packs in
# shotkit-brand-packs/. The name REPO_ROOT is kept because every tool imports it.
REPO_ROOT = TOOLS_DIR.parent

# True when the tools run from an install rather than a repo clone.
INSTALLED = TOOLS_DIR.name == "shotkit-tools"

SKILLS_ROOT = REPO_ROOT / "skills"
BRAND_PACKS_DIR = REPO_ROOT / ("shotkit-brand-packs" if INSTALLED else "brand-packs")

# The seven skills shotkit ships. install.sh installs exactly these. After an install,
# ~/.claude/skills/ also holds every other skill the user has, so any tool that walks
# skills/ walks these seven and nothing else.
SHOTKIT_SKILLS = (
    "shotkit",
    "brand-lock-extractor",
    "storyboard-architect",
    "long-form-architect",
    "visual-prompt-forge",
    "visual-asset-critic",
    "storyboard-html-preview",
)


def shotkit_skill_dirs(skills_root: Path | None = None) -> list[Path]:
    """The shotkit skill directories under skills_root, whether or not they exist."""
    root = skills_root or SKILLS_ROOT
    return [root / name for name in SHOTKIT_SKILLS]


def shown_path(path: Path) -> Path:
    """A path relative to REPO_ROOT when it sits under it, else the path as given."""
    try:
        return path.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return path

CAPABILITIES_PATH = (
    REPO_ROOT / "skills" / "visual-prompt-forge" / "adapters" / "_capabilities.json"
)

# Roles tools/shots-to-html.py maps onto CSS variables. Documented in
# docs/brand-lock-anatomy.md so a brand-lock author knows the names are load-bearing.
PALETTE_ROLES = ("background", "ink", "accent", "muted", "rule")

RUN_ID_RE = re.compile(r"^([0-9]{8}T[0-9]{6}Z)-[0-9a-f]{8}$")
ISO_INSTANT_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
SHOT_ID_RE = re.compile(r"^shot_[0-9]{2,3}\Z")
TEXT_ID_RE = re.compile(r"^text_[0-9]{2,3}\Z")

HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}")
PLACEHOLDER_HEX_RE = re.compile(r"#_{6}")

# | Role | `#RRGGBB` | Use | rows in a brand-lock Palette table.
PALETTE_ROW_RE = re.compile(
    r"^\|\s*([A-Za-z][A-Za-z0-9\s()/-]*?)\s*\|\s*`?(#(?:[0-9A-Fa-f]{6}|_{6}))`?\s*\|"
)

SNAPSHOT_TAKEN_RE = re.compile(r"<!--\s*snapshot taken:\s*(.+?)\s*-->")
SNAPSHOT_SOURCE_RE = re.compile(r"<!--\s*source:\s*(.+?)\s*-->")

IMAGE_EXTS = ("png", "jpg", "jpeg", "webp")
CLIP_EXTS = ("mp4", "mov", "m4v", "webm")


# --------------------------------------------------------------------------
# Hashing
# --------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    """SHA-256 of a file's bytes, read in chunks so large frames do not load whole."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    """SHA-256 of a string, UTF-8 encoded."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Run identity
# --------------------------------------------------------------------------

def make_run_id(now: datetime | None = None, nonce: str | None = None) -> str:
    """Build a run_id. Pass `now` and `nonce` to make it reproducible in tests."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    if nonce is None:
        nonce = sha256_text(now.isoformat() + str(id(now)))[:8]
    return f"{stamp}-{nonce}"


def iso_instant(now: datetime | None = None) -> str:
    """UTC ISO-8601 to second precision with a trailing Z."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def run_id_timestamp(run_id: str) -> str | None:
    """Extract the compact timestamp from a run_id, or None if malformed."""
    m = RUN_ID_RE.match(run_id or "")
    return m.group(1) if m else None


# --------------------------------------------------------------------------
# JSON loading
# --------------------------------------------------------------------------

def load_json(path: Path) -> tuple[dict | list | None, str | None]:
    """Return (data, error). Exactly one of the two is None."""
    if not path.exists():
        return (None, f"file does not exist: {path}")
    try:
        return (json.loads(path.read_text(encoding="utf-8")), None)
    except ValueError as e:  # not JSON, or not text at all
        return (None, f"invalid JSON: {e}")
    except OSError as e:
        return (None, f"cannot read: {e}")


# --------------------------------------------------------------------------
# Capability matrix
# --------------------------------------------------------------------------

def capability_ids(caps_path: Path | None = None) -> set[str]:
    """Generator ids from the capability matrix. Empty set if it cannot be read."""
    data, err = load_json(caps_path or CAPABILITIES_PATH)
    if err or not isinstance(data, dict):
        return set()
    return {
        g["id"]
        for g in data.get("generators", [])
        if isinstance(g, dict) and isinstance(g.get("id"), str)
    }


def capability_map(caps_path: Path | None = None) -> dict[str, dict]:
    """Generator id to its full capability entry."""
    data, err = load_json(caps_path or CAPABILITIES_PATH)
    if err or not isinstance(data, dict):
        return {}
    return {
        g["id"]: g
        for g in data.get("generators", [])
        if isinstance(g, dict) and isinstance(g.get("id"), str)
    }


# --------------------------------------------------------------------------
# Brand-lock parsing
# --------------------------------------------------------------------------

def parse_palette(text: str) -> dict[str, str]:
    """Role (lowercased) to hex value, from a brand-lock Palette table."""
    palette: dict[str, str] = {}
    for line in text.splitlines():
        m = PALETTE_ROW_RE.match(line)
        if m:
            palette[m.group(1).strip().lower()] = m.group(2).strip()
    return palette


def palette_hexes(text: str) -> set[str]:
    """Every real (non-placeholder) hex in a brand-lock, lowercased."""
    return {h.lower() for h in HEX_RE.findall(text)}


def is_unconfigured(text: str) -> bool:
    """True when the brand-lock still carries template placeholders in its palette."""
    return bool(PLACEHOLDER_HEX_RE.search(text))


def parse_typography(text: str) -> dict[str, str | None]:
    """
    Pull font names out of a brand-lock Typography section.

    Matches the documented format:
        **Display font:** `Inter Black 900`, headline weight, ...
        **Body font:** `Inter Medium 500`, body copy, ...
        **Mono font:** `JetBrains Mono Regular`, code, data, ...

    Mono is optional. A brand-lock that declares one has three legal overlay fonts,
    not two, which is why the font check reads all three rather than assuming a pair.
    """
    out: dict[str, str | None] = {
        "display_font": None,
        "body_font": None,
        "mono_font": None,
    }
    # The value has to be backticked and sit immediately after the label. That is what
    # separates a real declaration from the template's instructional prose
    # ("**Display font:** font name, weights used (e.g. `Inter Black 900`)"), which
    # would otherwise resolve to the example font.
    for key, label in (
        ("display_font", "Display"),
        ("body_font", "Body"),
        ("mono_font", "Mono"),
    ):
        pattern = re.compile(
            r"^\*\*" + label + r"\s+font[^:*]*:?\*\*[ \t]*`([^`\n]+)`",
            re.IGNORECASE | re.MULTILINE,
        )
        m = pattern.search(text)
        if m:
            value = m.group(1).strip()
            if value and not value.startswith("_"):
                out[key] = value
    return out


# Weight names a brand-lock may write after the family, and the CSS weight each means.
WEIGHT_NAMES = {
    "thin": 100,
    "hairline": 100,
    "extralight": 200,
    "ultralight": 200,
    "light": 300,
    "regular": 400,
    "normal": 400,
    "book": 400,
    "medium": 500,
    "semibold": 600,
    "demibold": 600,
    "bold": 700,
    "extrabold": 800,
    "ultrabold": 800,
    "black": 900,
    "heavy": 900,
}

# The overlay weight enum in text-overlays.schema.json, as CSS weights.
OVERLAY_WEIGHTS = {
    "regular": 400,
    "medium": 500,
    "semibold": 600,
    "bold": 700,
    "extrabold": 800,
    "black": 900,
}

_WIDTH_RE = re.compile(r"^(?:wdth|width)[=:]?(\d+(?:\.\d+)?)%?$", re.IGNORECASE)


def parse_font_spec(value: str | None) -> dict:
    """
    Split a brand-lock font value into family, weight, width and italic.

    The value is the family name followed by optional descriptors, in any order:
    a weight name (`SemiBold`), a numeric weight (`600`), a width (`wdth 80`), and
    `Italic`. Examples:

        `Inter Black 900`          -> Inter, 900
        `Archivo Bold 700 wdth 80` -> Archivo, 700, width 80
        `IBM Plex Mono Regular`    -> IBM Plex Mono, 400
        `Source Sans 3`            -> Source Sans 3 (3 is not a weight)

    The family is every token before the first descriptor. Writing the whole value
    into a CSS font-family made the declaration invalid, because `Archivo SemiBold
    600` is not a family name, and the page fell back to the browser default.
    """
    out: dict = {"family": None, "weight": None, "width": None, "italic": False}
    if not value:
        return out
    tokens = value.replace(",", " ").split()
    family: list[str] = []
    in_descriptors = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        low = tok.lower().replace("-", "")
        width = _WIDTH_RE.match(tok)
        if low in ("wdth", "width") and i + 1 < len(tokens):
            nxt = tokens[i + 1].rstrip("%")
            try:
                out["width"] = float(nxt)
                in_descriptors = True
                i += 2
                continue
            except ValueError:
                pass
        if width:
            out["width"] = float(width.group(1))
            in_descriptors = True
        elif low in WEIGHT_NAMES:
            out["weight"] = out["weight"] or WEIGHT_NAMES[low]
            in_descriptors = True
        elif low == "italic":
            out["italic"] = True
            in_descriptors = True
        elif tok.isdigit() and 100 <= int(tok) <= 1000:
            out["weight"] = int(tok)
            in_descriptors = True
        elif not in_descriptors:
            family.append(tok)
        i += 1
    if out["width"] is not None and out["width"] == int(out["width"]):
        out["width"] = int(out["width"])
    out["family"] = " ".join(family) or None
    return out


def parse_snapshot_header(text: str) -> dict[str, str | None]:
    """The two provenance comments storyboard-architect writes at the top of a snapshot."""
    taken = SNAPSHOT_TAKEN_RE.search(text)
    source = SNAPSHOT_SOURCE_RE.search(text)
    return {
        "snapshot_taken": taken.group(1).strip() if taken else None,
        "source": source.group(1).strip() if source else None,
    }


# --------------------------------------------------------------------------
# Output-tree conventions
# --------------------------------------------------------------------------

def round_dirs(output_dir: Path, kind: str) -> list[tuple[int, Path]]:
    """
    Sorted (round_number, path) for output_dir/<kind>/round-N directories.

    `kind` is 'frames', 'critiques', or 'prompts'.
    """
    base = output_dir / kind
    if not base.is_dir():
        return []
    found: list[tuple[int, Path]] = []
    for child in base.iterdir():
        # A round folder that is a link out of the run folder is not this run's round.
        if child.is_dir() and child.name.startswith("round-") and inside(output_dir, child):
            suffix = child.name[len("round-"):]
            if suffix.isascii() and suffix.isdigit():
                found.append((int(suffix), child))
    return sorted(found)


def files_named(directory: Path, stem: str, exts: tuple[str, ...]) -> list[Path]:
    """
    The files called `stem` with one of these extensions, in the order of `exts`.

    A camera or an app can write .PNG or .MOV. Most Linux disks hold that as a different name
    from .png, so asking for the usual spelling alone would miss it there and find it on a Mac.

    `stem` is only ever compared with the names in the folder and never made into a path, so
    a name such as ../secret finds nothing, whoever sent it.
    """
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []
    found = []
    for ext in exts:
        usual = f"{stem}.{ext}"
        same = [name for name in names if name.lower() == usual.lower()]
        found += sorted(same, key=lambda name: name != usual)  # the usual spelling first
    return [directory / name for name in found if (directory / name).exists()]


def find_frame(output_dir: Path, shot_id: str, round_no: int | None = None) -> Path | None:
    """
    Locate a frame for a shot by the path convention.

    Prefers the highest-numbered round under frames/, then falls back to the
    legacy flat generated/ directory so pre-3.0.0 projects still render.
    """
    candidates = round_dirs(output_dir, "frames")
    if round_no is not None:
        candidates = [(n, p) for n, p in candidates if n == round_no]
    for _, directory in reversed(candidates):
        for candidate in files_named(directory, shot_id, IMAGE_EXTS):
            if own_file(output_dir, candidate):
                return candidate
    for candidate in files_named(output_dir / "generated", shot_id, IMAGE_EXTS):
        if own_file(output_dir, candidate):
            return candidate
    return None


def find_clip(output_dir: Path, shot_id: str) -> Path | None:
    """The clip in use for a shot: the newest round's, in the order the board looks for them."""
    for _, directory in reversed(round_dirs(output_dir, "clips")):
        for path in files_named(directory, shot_id, CLIP_EXTS):
            if own_file(output_dir, path):
                return path
    return None


def other_clips(output_dir: Path, shot_ids: list[str]) -> tuple[list[str], list[str]]:
    """
    Clip files the tools do not use: (rivals, strays).

    A rival is named for a shot and sits beside or after the clip in use, so someone looking
    in the folder could take it for the one that ships: shot_01.mov next to shot_01.mp4. A stray is named for no shot in
    the plan, such as "shot_02 final.mov", or lies outside the round folders. An older round of a shot is neither.
    """
    def is_clip(path: Path) -> bool:
        return path.suffix.lstrip(".").lower() in CLIP_EXTS and not path.name.startswith(".") and path.is_file()

    in_use = {shot: find_clip(output_dir, shot) for shot in shot_ids}
    rounds = {shot: int(path.parent.name[len("round-"):]) for shot, path in in_use.items() if path}
    base = output_dir / "clips"
    loose = sorted(base.iterdir()) if base.is_dir() and inside(output_dir, base) else []
    rivals, strays = [], [str(path.relative_to(output_dir)) for path in loose if is_clip(path)]
    for round_no, directory in round_dirs(output_dir, "clips"):
        for path in sorted(directory.iterdir()):
            if not is_clip(path):
                continue
            shot = next((s for s in (path.stem, path.stem.lower()) if s in in_use), None)
            if shot is None:
                strays.append(str(path.relative_to(output_dir)))
            elif not (in_use[shot] and path.samefile(in_use[shot])) and round_no >= rounds.get(shot, 0):
                rivals.append(str(path.relative_to(output_dir)))
    return rivals, strays


def twin_pictures(output_dir: Path) -> list[tuple[int, str, list[str]]]:
    """
    Shots with more than one picture in one round: [(round, shot id, paths)].

    A round holds one picture per shot. With shot_02.png beside shot_02.jpg the tools can
    show one and check the other, so neither the review nor an approval means anything.
    Two folders for one round (round-2 and round-02) are the same trap. The old flat
    generated/ folder counts for a shot that has nothing in frames/, which is when it is used.
    """
    names: dict[tuple[int, str], list[str]] = {}

    def collect(round_no: int, directory: Path, skip: set[str]) -> None:
        for path in sorted(directory.iterdir()):
            if path.suffix.lstrip(".").lower() in IMAGE_EXTS and SHOT_ID_RE.match(path.stem) and path.stem not in skip:
                names.setdefault((round_no, path.stem), []).append(str(path.relative_to(output_dir)))

    for round_no, directory in round_dirs(output_dir, "frames"):
        collect(round_no, directory, set())
    legacy = output_dir / "generated"
    if legacy.is_dir() and inside(output_dir, legacy):
        collect(1, legacy, {shot for _, shot in names})
    return [(round_no, shot, found) for (round_no, shot), found in sorted(names.items()) if len(found) > 1]


def inside(root: Path, path: Path) -> bool:
    """
    Whether a path stays in the run folder once `..` and links are followed.

    A plan, a media list or a card file can come from someone else. Any path one of them
    names is tested with this before it is read, copied, embedded or uploaded.
    """
    try:
        return root.resolve() in path.resolve().parents
    except (OSError, ValueError, RuntimeError):  # RuntimeError: a link that loops
        return False


def own_file(root: Path, path: Path) -> bool:
    """
    Whether a file is this run's own: a real file inside the run folder, with no hidden
    part in its path, and not reached through a link that leaves the folder.

    Every tool that shows, embeds, copies, exports or uploads a run's file asks this
    first. A file that fails is treated as missing. To keep a run on another disk, link
    the whole run folder, not a folder or a file inside it.
    """
    try:
        if not path.is_file() or not inside(root, path):
            return False
        return not any(part.startswith(".") for part in path.resolve().relative_to(root.resolve()).parts)
    except (OSError, ValueError, RuntimeError):
        return False


class Stop(Exception):
    """A problem to print as one line and exit on, not a traceback."""


def own_folder(root: Path, folder: Path) -> Path:
    """
    A folder a tool is about to write in or clear, once it is known to be in the run.

    A run folder can come from someone else with a link planted in it. Asked before
    anything is made, so a link that leads out stops the tool with nothing changed.
    """
    try:
        ours = folder.resolve() == root.resolve() or inside(root, folder)
    except (OSError, ValueError, RuntimeError):
        ours = False
    if not ours:
        try:
            name = folder.relative_to(root)
        except ValueError:
            name = folder
        raise Stop(f"{name} is a link out of this run folder, so nothing was written there. Remove the link and run this again.")
    return folder


def own_place(root: Path, path: Path) -> Path:
    """
    Where a tool may write a file of this run: its folder is in the run, and a link that
    sits under the file's own name is removed, so the write makes a file and never goes
    through the link.
    """
    own_folder(root, path.parent)
    if path.is_symlink():
        path.unlink()
    return path


def links_work(folder: Path) -> bool:
    """Whether this computer lets a test make a link. Windows may not."""
    probe = folder / "link-probe"
    try:
        probe.symlink_to(folder, target_is_directory=True)
        probe.unlink()
        return True
    except OSError:
        return False


def own_page(root: Path, name: str) -> Path:
    """
    Where a page goes. A name in the run folder is held to own_place. A path typed with
    --out that leads elsewhere is the person's own choice, and is left as it is.
    """
    path = root / name
    if Path(name).is_absolute() or ".." in Path(name).parts:
        return path
    return own_place(root, path)


def is_picture(path: Path) -> bool:
    """Whether a file is named as a picture the tools embed: PNG, JPEG or WebP."""
    return path.suffix.lstrip(".").lower() in IMAGE_EXTS


# A reference is a plain relative path. A colon makes it an address (javascript:, C:),
# a backslash is read by a browser as a slash, and a control character or a space at
# either end is dropped by a browser before it reads the address.
_NOT_A_PATH_RE = re.compile(r"[:\\\x00-\x1f\x7f]|^\s|\s\Z")


def folder_ref(root: Path, ref, default: str | None = None) -> tuple[str, Path | None]:
    """
    (the reference as written, its path) for a file a plan names, such as the brand lock.

    The path is None when the reference is not a plain relative path inside the run
    folder: one that climbs out with `..`, an absolute path, a hidden file such as
    `.env`, or an address such as `javascript:`, however it is spelled.
    Callers treat None as a missing file and never read or link it.
    """
    if not isinstance(ref, str) or not ref:
        ref = default
    if not isinstance(ref, str) or not ref:
        return ("", None)
    if _NOT_A_PATH_RE.search(ref) or ref.startswith(("/", "~")) or not inside(root, root / ref):
        return (ref, None)
    if any(part.startswith(".") for part in Path(ref).parts):
        # A hidden file or folder, such as .env or .git. Never a plan's own material.
        return (ref, None)
    return (ref, root / ref)


def csv_cell(value) -> str:
    """
    Text for a spreadsheet cell. A cell that starts with =, +, - or @ is read as a
    formula when the file is opened, so it gets a leading apostrophe and stays text.
    """
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def lock_picture(output_dir: Path, lock: dict) -> Path | None:
    """
    The approved picture of a lock in a long piece, or None while there is none.

    It is the file the lock's `image` names, or locks/<id>.<ext>. shots.json is written
    once, so a picture made later is found by its name, not by an edit to the plan. A
    path that leaves the run folder is never read, whatever the plan says.
    """
    lock_id = lock.get("id")
    if not isinstance(lock_id, str):
        return None
    named = folder_ref(output_dir, lock.get("image"))[1]
    candidates = [named] if named is not None else []
    candidates += files_named(output_dir / "locks", lock_id, IMAGE_EXTS)
    for path in candidates:
        if own_file(output_dir, path) and is_picture(path):
            return path
    return None


def critique_paths(output_dir: Path) -> list[Path]:
    """
    Every critique file in an output tree, newest layout first.

    New layout: critiques/round-N/shot_NN.critique.json
    Legacy:     critique.json at the output root
    """
    found: list[Path] = []
    for _, directory in round_dirs(output_dir, "critiques"):
        found.extend(sorted(directory.glob("*.critique.json")))
        found.extend(sorted(directory.glob("*.json")))
    legacy = output_dir / "critique.json"
    if legacy.exists():
        found.append(legacy)
    # Preserve order, drop duplicates from the two globs above.
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in found:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(path)
    return unique


def as_overlay_ids(value) -> list[str]:
    """Normalise shots.json on_screen_text (null, string, or array) to a list."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def as_shot_ids(value) -> list[str]:
    """Normalise text-overlays.json shot_id (string or array) to a list."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


SKETCH_TEMPLATE = SKILLS_ROOT / "storyboard-html-preview" / "templates" / "sketch.js.tpl"


def sketch_spec(shot: dict, aspect: str, text_positions: list, prev_id=None, next_id=None) -> dict:
    """
    What a page needs to draw a sketch frame for a shot with no picture yet.

    The board and the client page draw it in the browser from this, with the same code
    (templates/sketch.js.tpl), so a run with nothing made still reads as a storyboard. A
    shot the user's media does not have is labelled To shoot. An optional generated
    bridge is labelled Transition and drawn as the two shots it joins.
    """
    src = shot.get("source") if isinstance(shot.get("source"), dict) else {}
    kind = src.get("type")
    bridge = kind == "generate" and (shot.get("optional") is True or isinstance(src.get("start"), str))

    def num(sid):
        return sid.replace("shot_", "") if isinstance(sid, str) and SHOT_ID_RE.match(sid) else None

    def word(key, limit=40):
        value = shot.get(key)
        return value[:limit] if isinstance(value, str) else None

    return {
        "n": num(shot.get("id")),
        "seed": shot.get("id") if isinstance(shot.get("id"), str) else "",
        "label": "Transition" if bridge else "To shoot" if kind == "missing" else "Sketch",
        "bridge": bridge,
        "from": num(src.get("start") or prev_id) if bridge else None,
        "to": num(src.get("end") or next_id) if bridge else None,
        "aspect": aspect if isinstance(aspect, str) else "16:9",
        "framing": word("framing"),
        "angle": word("angle"),
        "motion": word("motion"),
        "dof": word("depth_of_field"),
        "subject": word("subject", 400),
        "card": src.get("card") if kind == "design" and isinstance(src.get("card"), str) else None,
        "text": sorted({p for p in text_positions if isinstance(p, str)}),
    }
