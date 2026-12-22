#!/usr/bin/env python3
"""
Make the frames and clips for a storyboard on fal.ai, with your own fal key.

Shotkit writes the prompts. This sends them. It is optional: every prompt still works
pasted into a generator by hand. It needs Python 3 and nothing else.

    python tools/generate.py output/ --model flux              # show the plan, spend nothing
    python tools/generate.py output/ --model flux --yes        # make every missing frame
    python tools/generate.py output/ --model kling --yes       # a clip per shot, from its frame
    python tools/generate.py output/ --model flux --shots shot_02,shot_04 --yes
    python tools/generate.py output/ --model fal-ai/nano-banana-2 --prompts nano-banana --yes
    python tools/generate.py --list "image-to-video"           # search fal's models
    python tools/generate.py --selftest

--model is a Shotkit generator name (flux, nano-banana, seedream, ideogram, gpt-image,
kling, seedance, hailuo) or any fal model id. A generator name uses the fal model listed
for it in fal-models.json, which you can edit. For any other fal id, --prompts says which
of Shotkit's prompt files to send.

Nothing is spent without --yes. Without it the command prints what it would send. fal
bills your account for each generation at the price on that model's page.

The key. Set FAL_KEY in the environment, or put a line `FAL_KEY=...` in a file named
.env in the project folder or in the tools folder. It is read, sent to fal and never
printed or written anywhere.

Where things go. A still is saved as frames/round-N/shot_NN.ext, which is where the
critic and the board look. A clip is saved as clips/round-N/shot_NN.mp4. Every request
is written to generations.jsonl with its fal request id as soon as it is submitted, so a
run that is interrupted can still be traced. A frame the critic has reviewed is never
replaced.

How the request is built. Each fal model publishes its inputs. This reads that schema
and fills what the model accepts: the prompt, the aspect ratio in whichever form the
model takes it, one image, PNG when offered, the seed from the prompt file, and for a
video model the shot's frame and its length. A model released next month works without
a change here.

Sound. A clip is made silent. It carries sound when shots.json says so with
project.audio.clips_have_sound, or when this run is given --sound, and only on a model
that offers it. shots.json is pinned by hash in run.json once the plan is written, so
--sound is the way to ask for sound afterwards. Do not edit shots.json to do it.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from _shotkit import (
    CLIP_EXTS, IMAGE_EXTS, SHOT_ID_RE, files_named, folder_ref, inside, is_picture, iso_instant, load_json, own_file, round_dirs,
    sha256_file,
)

TOOLS = Path(__file__).resolve().parent
MODELS_FILE = TOOLS / "fal-models.json"
QUEUE = os.environ.get("SHOTKIT_FAL_QUEUE", "https://queue.fal.run")
API = os.environ.get("SHOTKIT_FAL_API", "https://fal.ai/api")
AGENT = "shotkit"
# The most requests one run sends unless --max-jobs raises it. fal bills each one.
MAX_JOBS = 20
# The largest result that is saved. A reply past this is not a frame or a short clip.
MAX_DOWNLOAD_BYTES = 1 << 30
# How many status checks in a row may fail to connect before a request is given up on.
POLL_RETRIES = 6
# Seconds before the second status check, and between tries at a download.
POLL_PAUSE = 1.0
DOWNLOAD_PAUSE = 1.5

SHOT_HEADER = re.compile(r"^#\s*(?:revision\s+of\s+)?(shot_\d{2,3})\b", re.IGNORECASE)
MIME_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "video/mp4": "mp4"}
EXT_MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}

# The names fal models use for the picture a video starts from, most common first.
# The settings a prompt file's `# params:` line may set beyond the seed and the negative
# prompt. Each must also be a value the model lists.
PARAMS_FROM_PROMPT = ("resolution",)
# A saved result gets the same permissions any new file in the folder would get.
_UMASK = os.umask(0)
os.umask(_UMASK)
# The inputs an image model takes its reference pictures on, most models first.
REF_KEYS = ("image_urls", "reference_image_urls", "input_image_urls")
START_IMAGE_KEYS = ("start_image_url", "image_url", "first_frame_url", "first_frame_image", "image")
# The names fal models use for the picture a video ends on.
END_IMAGE_KEYS = ("tail_image_url", "end_image_url", "last_frame_url", "last_frame_image", "end_image")
# project aspect -> fal's named image sizes, for models that take image_size.
IMAGE_SIZES = {
    "16:9": "landscape_16_9", "9:16": "portrait_16_9", "1:1": "square_hd",
    "4:3": "landscape_4_3", "3:4": "portrait_4_3", "4:5": "portrait_4_3",
}


class Stop(Exception):
    """A problem to print as one line and exit on, not a traceback."""


class Unreachable(Stop):
    """fal did not answer, or answered with something unreadable. The request may still
    be running there and may still be billed, so it is picked up again, not sent again."""


class Ended(Stop):
    """fal says the request is over with nothing to save: it failed there, it was
    cancelled, it is unknown, or its result holds no picture. Only this lets a shot be
    sent a second time."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A request that carries the key is answered by the host it was sent to, or not at all."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _HttpsRedirect(urllib.request.HTTPRedirectHandler):
    """A result may move, but only to another https address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlparse(newurl).scheme != "https":
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


KEYED = urllib.request.build_opener(_NoRedirect)
FETCH = urllib.request.build_opener(_HttpsRedirect)


# --------------------------------------------------------------------------
# fal
# --------------------------------------------------------------------------

def find_key(project: Path | None) -> str | None:
    """FAL_KEY from the environment, then from a .env in the project or tools folder."""
    return find_key_and_source(project)[0]


def find_key_and_source(project: Path | None) -> tuple[str | None, str | None]:
    """(the key, where it came from). The source is named before anything is sent, so a
    key that came with someone else's run folder is seen for what it is."""
    if os.environ.get("FAL_KEY"):
        return (os.environ["FAL_KEY"].strip(), "the FAL_KEY environment variable")
    places = [Path.cwd() / ".env", TOOLS / ".env"]
    if project is not None:
        places[:0] = [project / ".env", project.parent / ".env"]
    for path in places:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            found = re.match(r"\s*(?:export\s+)?FAL_KEY\s*=\s*['\"]?([^'\"\s#]+)", line)
            if found:
                return (found.group(1), str(path))
    return (None, None)


def http(url: str, key: str | None = None, body: dict | None = None, timeout: int = 60):
    headers = {"User-Agent": AGENT, "Accept": "application/json"}
    data = None
    if key:
        to = urllib.parse.urlparse(url)
        if to.scheme != "https" and to.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise Stop(f"the fal key is only sent over https, so nothing was sent to {to.scheme}://{to.netloc}")
        headers["Authorization"] = f"Key {key}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        with KEYED.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "replace")[:400]
        where = url.split("?")[0]
        if err.code in (401, 403):
            problem: Stop = Stop("fal refused the key. Check FAL_KEY, and that the account has credit.")
        elif err.code == 404:
            problem = Ended(f"fal answered 404 for {where}: {detail}")
        elif err.code in (408, 425, 429) or err.code >= 500 or 300 <= err.code < 400:
            # Busy, timed out, or sent elsewhere. None of these says the request is over.
            problem = Unreachable(f"fal answered {err.code} for {where}: {detail}")
        else:
            problem = Stop(f"fal answered {err.code} for {where}: {detail}")
        problem.code = err.code
        raise problem from None
    except urllib.error.URLError as err:
        raise Unreachable(f"could not reach {urllib.parse.urlparse(url).netloc}: {err.reason}") from None
    except OSError as err:  # a read that timed out or a dropped connection
        raise Unreachable(f"lost the connection to {urllib.parse.urlparse(url).netloc}: {err}") from None
    except ValueError:
        raise Unreachable(f"{urllib.parse.urlparse(url).netloc} sent a reply that is not JSON") from None


def model_schema(endpoint: str) -> dict:
    """The input properties a fal model accepts, and which ones it requires."""
    doc = http(f"{API}/openapi/queue/openapi.json?endpoint_id={urllib.parse.quote(endpoint, safe='/')}")
    schemas = (doc.get("components") or {}).get("schemas") or {}
    name = next((k for k in schemas if k.endswith("Input")), None)
    if name is None:
        raise Stop(f"fal has no model called {endpoint}. Search with: sk generate --list <words>")
    spec = schemas[name]
    return {"properties": spec.get("properties") or {}, "required": spec.get("required") or []}


def enum_of(prop: dict) -> list:
    values = list(prop.get("enum") or [])
    for option in prop.get("anyOf") or []:
        values.extend(option.get("enum") or [])
    return values


def is_video(schema: dict) -> bool:
    return any(key in schema["properties"] for key in START_IMAGE_KEYS)


def data_url(frame: Path) -> str:
    mime = EXT_MIME.get(frame.suffix.lstrip(".").lower(), "image/png")
    return f"data:{mime};base64," + base64.b64encode(frame.read_bytes()).decode("ascii")


def ref_key(schema: dict) -> str | None:
    """The input a model takes reference pictures on, or None when it takes none."""
    props = schema.get("properties") or {}
    return next((k for k in REF_KEYS if k in props), None)


def build_input(schema: dict, prompt: str, aspect: str, params: dict, frame: Path | None,
                seconds: float, end_frame: Path | None = None, sound: bool = False,
                refs: list[Path] | None = None) -> dict:
    """Fill the inputs this model accepts. Anything it does not list is left out."""
    props = schema["properties"]
    body: dict = {}
    if refs:
        key = ref_key(schema)
        if key is None:
            raise Stop("this model takes no reference pictures")
        most = props[key].get("maxItems")
        if isinstance(most, int) and len(refs) > most:
            raise Stop(f"this model takes at most {most} reference pictures and the prompt lists {len(refs)}")
        body[key] = [data_url(r) for r in refs]
    if "prompt" in props:
        body["prompt"] = prompt

    if "aspect_ratio" in props:
        allowed = enum_of(props["aspect_ratio"])
        if not allowed or aspect in allowed:
            body["aspect_ratio"] = aspect
    elif "image_size" in props and aspect in IMAGE_SIZES:
        allowed = enum_of(props["image_size"])
        if not allowed or IMAGE_SIZES[aspect] in allowed:
            body["image_size"] = IMAGE_SIZES[aspect]

    if "num_images" in props:
        body["num_images"] = 1
    if "output_format" in props and "png" in enum_of(props["output_format"]):
        body["output_format"] = "png"
    if "seed" in props and str(params.get("seed", "")).isdigit():
        body["seed"] = int(params["seed"])
    if "negative_prompt" in props and params.get("negative_prompt"):
        body["negative_prompt"] = params["negative_prompt"]
    # A prompt file can come from someone else's run folder, so only the settings named
    # in PARAMS_FROM_PROMPT pass, and only with a value the model itself lists. Nothing
    # that turns a safety check down or adds pictures to the bill gets through here.
    for name in PARAMS_FROM_PROMPT:
        if name in body or name not in props or name not in params:
            continue
        allowed = {str(v): v for v in enum_of(props[name])}
        if params[name] in allowed:
            body[name] = allowed[params[name]]

    start_key = next((k for k in START_IMAGE_KEYS if k in props), None)
    if start_key:
        if frame is None:
            raise Stop("this is a video model and the shot has no frame to start from")
        body[start_key] = data_url(frame)
        end_key = next((k for k in END_IMAGE_KEYS if k in props), None)
        if end_frame is not None and end_key:
            body[end_key] = data_url(end_frame)
        if "duration" in props:
            body["duration"] = pick_duration(props["duration"], seconds)
        # A clip is a silent picture unless the plan asks for sound, with
        # project.audio.clips_have_sound in shots.json, or the run is given --sound.
        # Whether sound changes the price is the model's own rule.
        if "generate_audio" in props:
            body["generate_audio"] = sound
    return body


def pick_duration(prop: dict, seconds: float):
    """The shortest length the model offers that covers the shot."""
    want = max(1, math.ceil(seconds))
    numbers = sorted(int(v) for v in enum_of(prop) if str(v).isdigit())
    as_text = any(isinstance(v, str) for v in enum_of(prop)) or prop.get("type") == "string"
    if numbers:
        chosen = next((n for n in numbers if n >= want), numbers[-1])
    else:
        chosen = max(want, int(prop.get("default") or 5) if str(prop.get("default") or "").isdigit() else want)
    return str(chosen) if as_text else chosen


def result_url(result: dict) -> tuple[str, str]:
    """(url, kind) from a fal result: the first image, or the video."""
    for key in ("images", "image", "video", "videos"):
        value = result.get(key)
        if isinstance(value, list) and value:
            value = value[0]
        if isinstance(value, dict) and value.get("url"):
            return (value["url"], "video" if key.startswith("video") else "image")
    # Delivered, and paid for, but not in a shape this tool can save. It is not sent again
    # on its own: the request stays open until --resend gives it up.
    raise Stop("fal returned no image or video this tool can save: " + json.dumps(result)[:300])


def same_host(url, base: str) -> bool:
    """Whether a URL fal sent back is on the queue this tool talks to."""
    if not isinstance(url, str):
        return False
    theirs, ours = urllib.parse.urlparse(url), urllib.parse.urlparse(base)
    return (theirs.scheme, theirs.netloc) == (ours.scheme, ours.netloc)


def queue_urls(endpoint: str, request_id: str, queued: dict) -> tuple[str, str]:
    """
    Where to ask about a request and where to fetch it. The key goes with both, so an
    address from a reply or from the log is used only when it is on the queue's own
    host, for this request id, under this model. Anything else is rebuilt from the id.
    """
    safe_id = urllib.parse.quote(str(request_id), safe="")
    base_path = urllib.parse.urlparse(QUEUE).path.rstrip("/")

    def ours(url, tail: str) -> bool:
        # On the queue's host, for this request id, under this model or the app it belongs to.
        if not same_host(url, QUEUE):
            return False
        path = urllib.parse.urlparse(url).path
        if not path.startswith(base_path + "/") or not path.endswith(f"/requests/{safe_id}{tail}"):
            return False
        app = path[len(base_path) + 1: -len(f"/requests/{safe_id}{tail}")]
        return bool(app) and (endpoint == app or endpoint.startswith(app + "/"))

    status = queued.get("status_url")
    response = queued.get("response_url")
    if not ours(status, "/status"):
        status = f"{QUEUE}/{endpoint}/requests/{safe_id}/status"
    if not ours(response, ""):
        response = f"{QUEUE}/{endpoint}/requests/{safe_id}"
    return status, response


PICK_UP = ("Run the same command again to pick it up. To give up on it and send the shot "
           "again, which fal may bill a second time, add --resend.")


def fetch_result(request_id: str, response_url: str, key: str) -> dict:
    """The finished request's result. fal reports a generation that failed as a finished
    request whose result is an error, so a refusal here means it is over, not open."""
    try:
        return http(response_url, key)
    except (Unreachable, Ended):
        raise
    except Stop as err:
        code = getattr(err, "code", None)
        if code is not None and 400 <= code < 500 and code not in (401, 403):
            raise Ended(f"fal request {request_id} finished with an error: {err}") from None
        raise


def wait_for(request_id: str, status_url: str, response_url: str, key: str, wait: int = 900) -> dict:
    """Ask fal about a submitted request until it is done, and return the result."""
    started = time.time()
    delay = POLL_PAUSE
    missed = 0
    while True:
        try:
            status = http(status_url, key)
            state = str(status.get("status") or "").upper()
            if state == "COMPLETED":
                return fetch_result(request_id, response_url, key)
            missed = 0
        except Unreachable as err:
            # One missed check is not a failed request. fal goes on working and billing.
            missed += 1
            if missed > POLL_RETRIES:
                raise Unreachable(f"{err}. Request {request_id} may still finish. {PICK_UP}") from None
            state = ""
        if state in ("FAILED", "ERROR", "CANCELLED"):
            raise Ended(f"fal request {request_id} ended {state}: {json.dumps(status)[:300]}")
        if time.time() - started > wait:
            raise Unreachable(f"fal request {request_id} is still running after {wait}s. {PICK_UP}")
        time.sleep(delay)
        delay = min(delay * 1.4, 6.0)


def run_request(endpoint: str, key: str, body: dict, on_submit, wait: int = 900) -> dict:
    """Submit to fal's queue, wait for it, and return the result."""
    queued = http(f"{QUEUE}/{endpoint}", key, body)
    request_id = queued.get("request_id")
    if not request_id:
        raise Stop("fal did not return a request id: " + json.dumps(queued)[:300])
    status_url, response_url = queue_urls(endpoint, request_id, queued)
    on_submit(request_id, status_url, response_url)
    return wait_for(request_id, status_url, response_url, key, wait)


def download(url: str, dest_stem: Path, kind: str) -> Path:
    # A result is fetched over https, or from the queue's own host. Never a file: or
    # ftp: address a reply happened to carry.
    if urllib.parse.urlparse(url).scheme != "https" and not same_host(url, QUEUE):
        raise Stop(f"fal returned a result address this tool will not open: {url[:120]}")
    last: Exception | None = None
    for attempt in range(6):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with FETCH.open(request, timeout=180) as response:
                mime = (response.headers.get("Content-Type") or "").split(";")[0].strip()
                data = response.read(MAX_DOWNLOAD_BYTES + 1)
            if len(data) > MAX_DOWNLOAD_BYTES:
                raise Stop(f"the result is over {MAX_DOWNLOAD_BYTES >> 20} MB, so it was not saved")
            ext = MIME_EXT.get(mime) or Path(urllib.parse.urlparse(url).path).suffix.lstrip(".").lower()
            if ext == "jpeg":
                ext = "jpg"
            if ext not in ("png", "jpg", "webp", "mp4"):
                ext = "mp4" if kind == "video" else "png"
            dest = dest_stem.with_suffix("." + ext)
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Written beside the frame and moved into place, so a cut-off run never leaves
            # half a picture where the board looks. A link at the frame's place is replaced.
            # The temporary file is made new (O_EXCL), so a link planted under its name in
            # a shared run folder is never followed.
            fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix="." + dest.name + ".", suffix=".part")
            try:
                os.fchmod(fd, 0o666 & ~_UMASK)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                os.replace(tmp, dest)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
            return dest
        except Stop:
            raise
        except (urllib.error.URLError, OSError) as err:
            last = err
            time.sleep(DOWNLOAD_PAUSE * (attempt + 1))
    # The result is still at fal. The next run asks for it again, it is not made again.
    raise Unreachable(f"could not download the result: {last}")


# --------------------------------------------------------------------------
# The run on disk
# --------------------------------------------------------------------------

def read_prompts(out_dir: Path, generator: str, base: str = "prompts") -> dict[str, dict]:
    """The newest prompt per shot for one generator: {shot_id: {round, file, body, params, refs}}.

    refs is the list of pictures the prompt names under `# refs:`, as written, comma
    separated. base "prompts/sketches" reads the sketch prompts."""
    found: dict[str, dict] = {}
    for round_no, directory in round_dirs(out_dir, base):
        for name in (f"{generator}.txt", f"revised-{generator}.txt"):
            path = directory / name
            if not own_file(out_dir, path):
                continue
            current = None
            for raw in path.read_text(encoding="utf-8").splitlines():
                header = SHOT_HEADER.match(raw)
                if header:
                    current = {"round": round_no, "file": str(path.relative_to(out_dir)), "body": [], "params": {}, "refs": []}
                    found[header.group(1).lower()] = current
                    continue
                if current is None:
                    continue
                if raw.lstrip().startswith("#"):
                    text = raw.lstrip().lstrip("#").strip()
                    if text.lower().startswith("params"):
                        current["params"] = parse_params(text.split(":", 1)[-1])
                    elif text.lower().startswith("refs") and text.split(":", 1)[-1].strip():
                        current["refs"] += [r.strip() for r in text.split(":", 1)[-1].split(",") if r.strip()]
                    continue
                current["body"].append(raw)
    for entry in found.values():
        entry["body"] = "\n".join(entry["body"]).strip()
    return {shot: entry for shot, entry in found.items() if entry["body"]}


def parse_params(text: str) -> dict:
    """`aspect_ratio=9:16, seed=41207, negative_prompt=text, logos` to a dict."""
    out: dict[str, str] = {}
    key = None
    for part in text.split(","):
        if "=" in part and re.match(r"\s*[A-Za-z_][A-Za-z0-9_]*\s*=", part):
            key, value = part.split("=", 1)
            key = key.strip()
            out[key] = value.strip()
        elif key:
            out[key] += "," + part
    return out


def existing(out_dir: Path, kind: str, round_no: int, shot_id: str) -> Path | None:
    exts = IMAGE_EXTS if kind in ("frames", "sketches") else CLIP_EXTS
    return next(iter(files_named(out_dir / kind / f"round-{round_no}", shot_id, exts)), None)


def newest_frame(out_dir: Path, shot_id: str) -> Path | None:
    """The frame a clip starts from. It is uploaded, so a file that is a link out of the
    run folder, or to a hidden file such as .env, is not this run's frame and is never returned."""
    for round_no, _ in reversed(round_dirs(out_dir, "frames")):
        path = existing(out_dir, "frames", round_no, shot_id)
        if path:
            return path if own_file(out_dir, path) else None
    return None


def bridge_frame(out_dir: Path, shot_id: str, last: bool) -> Path | None:
    """The frame a bridge starts or ends on: a clip's last frame if one was kept, else the shot's frame."""
    if not SHOT_ID_RE.match(shot_id):
        return None
    kept = out_dir / "media" / "ends" / f"{shot_id}.jpg"
    if last and own_file(out_dir, kept):
        return kept
    return newest_frame(out_dir, shot_id)


def accepted_earlier(out_dir: Path, reviews: str, shot_id: str, round_no: int) -> bool:
    """Whether a check in an earlier round accepted this shot."""
    for n, directory in round_dirs(out_dir, reviews):
        path = directory / f"{shot_id}.critique.json"
        if n < round_no and own_file(out_dir, path):
            data, err = load_json(path)
            if not err and isinstance(data, dict) and str(data.get("verdict") or "").upper() == "ACCEPT":
                return True
    return False


def last_verdict(out_dir: Path, shot_id: str, round_no: int) -> str | None:
    """What the newest check before this round said about a shot's frame."""
    for n, directory in reversed(round_dirs(out_dir, "critiques")):
        path = directory / f"{shot_id}.critique.json"
        if n < round_no and own_file(out_dir, path):
            data, err = load_json(path)
            if not err and isinstance(data, dict):
                return str(data.get("verdict") or "").upper() or None
    return None


def resolve_refs(out_dir: Path, refs: list[str]) -> tuple[list[Path], str | None]:
    """The reference pictures a prompt names, as files of this run, or the reason one is not.

    Each is uploaded, so each must be a plain path to a real picture inside the run folder,
    not hidden and not reached through a link out of it."""
    found: list[Path] = []
    for ref in refs:
        _, path = folder_ref(out_dir, ref)
        if path is None or not own_file(out_dir, path):
            return [], f"'{ref}' under '# refs:' is not a file in this run folder"
        if not is_picture(path):
            return [], f"'{ref}' under '# refs:' is not a picture"
        found.append(path)
    return found, None


def start_frame(out_dir: Path, refs: list[Path], frame: Path | None, end_frame: Path | None,
                stills: list[Path | None]) -> tuple[Path | None, str | None]:
    """
    The frame a clip starts from when its prompt names one under `# refs:`, or why not.

    A clip is sent with its start frame, and a bridge with its two ends. Any other picture
    on the line would be left out of a request that is paid for, so the shot is held back.
    `stills` are the frames of the two shots a bridge joins, which its prompt may name even
    when the bridge starts on the last frame kept from a clip.
    """
    named = [r.resolve() for r in refs]

    def is_one_of(ref: Path, allowed: list[Path | None]) -> bool:
        return any(p is not None and p.exists() and ref.samefile(p) for p in allowed)

    if end_frame is not None:
        if all(is_one_of(r, [frame, end_frame, *stills]) for r in named):
            return frame, None
        return None, "its prompt names a picture under '# refs:' that is not one of the two frames it bridges"
    if len(named) != 1:
        return None, ("a clip is sent with one picture, the frame it starts from. List only that frame "
                      "under '# refs:', as frames/round-N/<shot>.<ext>")
    if frame is None:
        return None, "no frame of its own to start the clip from"
    if not is_one_of(named[0], [frame]):
        return None, (f"its prompt starts from {refs[0].relative_to(out_dir)}, and the shot's newest frame is "
                      f"{frame.relative_to(out_dir)}. A clip starts from its own newest frame: name that one "
                      "picture under '# refs:'")
    return frame, None


def load_models() -> dict:
    data, err = load_json(MODELS_FILE)
    if err or not isinstance(data, dict):
        return {}
    return {k: v for k, v in (data.get("models") or {}).items() if isinstance(v, str)}


def plan(out_dir: Path, model: str, prompts_from: str | None, only: set[str] | None,
         replace: bool, sound: bool = False, sketches: bool = False) -> dict:
    shots_doc, err = load_json(out_dir / "shots.json")
    if err or not isinstance(shots_doc, dict):
        raise Stop(err or "shots.json is not readable")
    models = load_models()
    generator = prompts_from or (model if model in models else None)
    endpoint = models.get(model, model)
    if "/" not in endpoint:
        known = ", ".join(sorted(models)) or "none listed"
        raise Stop(f"'{model}' is not a generator Shotkit maps to fal ({known}) and not a fal model id.")
    if generator is None:
        raise Stop(f"{endpoint} is a fal model id, so say which prompt file to send: --prompts flux")
    base = "prompts/sketches" if sketches else "prompts"
    prompts = read_prompts(out_dir, generator, base)
    if not prompts:
        what = "sketch prompts" if sketches else "prompts"
        raise Stop(f"no {what} for '{generator}' in {out_dir}/{base}. Ask Claude: write {generator} {what}.")

    schema = model_schema(endpoint)
    video = is_video(schema)
    if sketches and video:
        raise Stop(f"{endpoint} makes clips. A sketch is a picture: use an image model.")
    kind = "clips" if video else "sketches" if sketches else "frames"
    reviews = "critiques/sketches" if sketches else "critiques"
    aspect = (shots_doc.get("project") or {}).get("aspect") or "16:9"
    audio = (shots_doc.get("project") or {}).get("audio")
    sound = sound or (isinstance(audio, dict) and audio.get("clips_have_sound") is True)
    jobs, skipped = [], []
    planned: set[str] = set()
    for shot in shots_doc.get("shots") or []:
        shot_id = shot.get("id") if isinstance(shot, dict) else None
        if not isinstance(shot_id, str) or not SHOT_ID_RE.match(shot_id):
            continue
        if only and shot_id not in only:
            continue
        if shot_id in planned:
            # The same id twice in the plan is one shot, and is sent once.
            continue
        planned.add(shot_id)
        entry = prompts.get(shot_id)
        if entry is None:
            skipped.append((shot_id, f"no {generator} prompt"))
            continue
        round_no = entry["round"]
        have = existing(out_dir, kind, round_no, shot_id)
        # A result is written into this run folder and nowhere else. A round folder, or a
        # file at the frame's place, that is a link out of it would send the result
        # there, so the shot is skipped before anything is paid for.
        round_dir = out_dir / kind / f"round-{round_no}"
        if (round_dir.exists() and not inside(out_dir, round_dir / "x")) or (not round_dir.exists() and not inside(out_dir, out_dir / kind / "x")):
            skipped.append((shot_id, f"{kind}/round-{round_no} is a link out of this folder. Keep it in the run folder"))
            continue
        # A link inside the folder is refused too: sketches/round-1 pointing at
        # frames/round-1 would write a sketch over a frame, past that frame's review.
        home = out_dir.resolve() / kind
        if (round_dir.exists() and round_dir.resolve() != home / f"round-{round_no}") or ((out_dir / kind).exists() and (out_dir / kind).resolve() != home):
            skipped.append((shot_id, f"{kind}/round-{round_no} is a link to another folder. Keep it a plain folder"))
            continue
        if have and not inside(out_dir, have):
            skipped.append((shot_id, f"{have.relative_to(out_dir)} is a link out of this folder, and is left as it is"))
            continue
        reviewed = (out_dir / reviews / f"round-{round_no}" / f"{shot_id}.critique.json").exists()
        if sketches and not replace and accepted_earlier(out_dir, reviews, shot_id, round_no):
            skipped.append((shot_id, "its sketch is approved in an earlier round. Add --replace to make it again"))
            continue
        if not video and not sketches and not replace and last_verdict(out_dir, shot_id, round_no) == "ACCEPT":
            # A later prompt file that happens to name the shot is not a decision to pay for it again.
            skipped.append((shot_id, "its frame is accepted in an earlier round. Add --replace to make it again"))
            continue
        if have and not video and reviewed:
            skipped.append((shot_id, f"round {round_no} {'sketch' if sketches else 'frame'} is reviewed and stays as it is"))
            continue
        if have and not replace:
            skipped.append((shot_id, f"already has {have.relative_to(out_dir)}"))
            continue
        frame = newest_frame(out_dir, shot_id) if video else None
        end_frame = None
        source = shot.get("source") if isinstance(shot.get("source"), dict) else {}
        if not video and source.get("type") in ("own", "design"):
            skipped.append((shot_id, "uses your own media"))
            continue
        refs: list[Path] = []
        needs = ref_key(schema)
        if not video and not entry.get("refs") and needs and needs in schema.get("required", []):
            # fal refuses it, so it is not sent: a model that edits pictures needs one.
            skipped.append((shot_id, f"{endpoint} needs reference pictures and the prompt lists none "
                                     "under '# refs:'. Use a model that makes a picture from words, such as flux-3"))
            continue
        if entry.get("refs"):
            # The prompt was written to go with pictures. Sent without them it is paid for
            # and wrong, so a shot whose pictures cannot all be sent is not sent at all.
            if video:
                # The start frame, named the way visual-prompt-forge asks for it. It is
                # settled below, once a bridge's two ends are known.
                refs, why = resolve_refs(out_dir, entry["refs"])
                if why:
                    skipped.append((shot_id, why))
                    continue
            elif ref_key(schema) is None:
                skipped.append((shot_id, f"its prompt lists pictures under '# refs:', and {endpoint} "
                                         "takes no reference pictures. Use a model that does, such as flux-3-edit"))
                continue
            else:
                refs, why = resolve_refs(out_dir, entry["refs"])
                most = schema["properties"][ref_key(schema)].get("maxItems")
                if not why and isinstance(most, int) and len(refs) > most:
                    why = f"its prompt lists {len(refs)} pictures and {endpoint} takes at most {most}"
                if why:
                    skipped.append((shot_id, why))
                    continue
        if video and source.get("type") == "generate" and source.get("start") and source.get("end"):
            # A bridge: it starts where one shot ends and ends where the next begins.
            frame = bridge_frame(out_dir, str(source["start"]), last=True) or frame
            end_frame = bridge_frame(out_dir, str(source["end"]), last=False)
            if end_frame is not None and not any(k in schema["properties"] for k in END_IMAGE_KEYS):
                skipped.append((shot_id, f"{endpoint} takes no end frame, so it cannot bridge two shots. Use one that does."))
                continue
        if video and refs:
            frame, why = start_frame(
                out_dir, refs, frame, end_frame,
                [newest_frame(out_dir, str(source[k])) for k in ("start", "end")
                 if source.get(k) and SHOT_ID_RE.match(str(source[k]))])
            if why:
                skipped.append((shot_id, why))
                continue
            refs = []  # sent as the start frame, not as references
        if video and frame is None:
            skipped.append((shot_id, "no frame to start the clip from"))
            continue
        seconds = float(shot.get("end") or 0) - float(shot.get("start") or 0)
        jobs.append({
            "shot": shot_id, "round": round_no, "prompt_file": entry["file"],
            "prompt": entry["body"], "params": entry["params"], "frame": frame,
            "end_frame": end_frame, "seconds": seconds,
            "dest": out_dir / kind / f"round-{round_no}" / shot_id,
            "refs": refs,
            # The user's own clip is never cleared away, whatever is made beside it.
            "replaces": (have, sha256_file(have)) if have and source.get("type") != "own" else None,
            "input": build_input(schema, entry["body"], aspect, entry["params"], frame, seconds, end_frame, sound, refs),
        })
    return {"endpoint": endpoint, "generator": generator, "video": video, "kind": kind,
            "aspect": aspect, "jobs": jobs, "skipped": skipped}


def describe(job: dict) -> str:
    shown = {k: v for k, v in job["input"].items() if k != "prompt" and not str(v).startswith(("data:", "['data:"))}
    if job["frame"] is not None:
        shown["from"] = job["frame"].name
    if job.get("end_frame") is not None:
        shown["to"] = job["end_frame"].name
    if job.get("refs"):
        shown["refs"] = " + ".join(r.name for r in job["refs"])
    return ", ".join(f"{k}={v}" for k, v in shown.items())


def pending_requests(log_path: Path) -> dict[tuple, dict]:
    """
    Requests that were sent and never saved, by (kind, shot, round, model, input hash).

    A request is open from its `submitted` line until a `saved` line, a `failed` line
    that says fal ended it, or an `abandoned` line written by --resend. Sending an open
    request again would be billed a second time, so the next run asks fal for it by id.
    Nothing but fal's own word or --resend closes one.
    """
    pending: dict[tuple, dict] = {}
    if not log_path.is_file():
        return pending
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        # Lines written before sketches existed carry no kind. They were frames or clips,
        # so they stay findable by a frame or clip run and never by a sketch run.
        slot = (entry.get("kind") or "media", entry.get("shot"), entry.get("round"), entry.get("model"), entry.get("input_sha256"))
        event = entry.get("event")
        if event == "submitted" and entry.get("request_id") and entry.get("input_sha256"):
            pending[slot] = entry
        elif event == "failed" and entry.get("resumable"):
            continue
        elif event in ("saved", "failed", "abandoned"):
            pending.pop(slot, None)
            # A frame or clip closes the same request written before lines had a kind,
            # and an old line with no kind closes a frame or clip written after.
            rest = slot[1:]
            if slot[0] in ("media", "frames", "clips"):
                for kind in ("media", "frames", "clips"):
                    pending.pop((kind,) + rest, None)
    return pending


def execute(out_dir: Path, the_plan: dict, key: str, workers: int, resend: bool = False) -> int:
    log_path = out_dir / "generations.jsonl"
    lock = threading.Lock()
    # The log is opened before anything is sent. A request whose id cannot be written
    # down is a request that cannot be picked up, so no log means no run.
    if log_path.is_symlink() or (log_path.exists() and not own_file(out_dir, log_path)):
        raise Stop(f"{log_path.name} is a link or not a plain file in this folder. Nothing was sent.")
    try:
        ends_clean = not log_path.is_file() or log_path.stat().st_size == 0 or log_path.read_bytes()[-1:] == b"\n"
        fd = os.open(log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o644)
        handle = os.fdopen(fd, "a", encoding="utf-8")
    except OSError as err:
        raise Stop(f"cannot write {log_path.name} in this folder ({err.strerror or err}). Nothing was sent.") from None
    try:
        import fcntl
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise Stop("another sk generate is running on this folder. Nothing was sent. "
                       "Wait for it to finish, then run this again.") from None
    except ImportError:
        pass  # no file locks on this system
    if not ends_clean:
        handle.write("\n")  # a line cut short by an earlier run must not swallow the next one
    pending = pending_requests(log_path)

    def log(entry: dict) -> None:
        with lock:
            handle.write(json.dumps(entry) + "\n")
            handle.flush()

    def one(job: dict) -> tuple[str, str | None]:
        base = {
            "shot": job["shot"], "round": job["round"], "model": the_plan["endpoint"],
            "kind": the_plan["kind"], "prompt_file": job["prompt_file"],
            "prompt_sha256": hashlib.sha256(job["prompt"].encode("utf-8")).hexdigest(),
            # Everything that was sent: the prompt, the size, the seed, the start frame.
            # An open request is picked up only by a job that would send the same thing.
            "input_sha256": hashlib.sha256(json.dumps(job["input"], sort_keys=True).encode("utf-8")).hexdigest(),
        }
        request = {"id": None}

        def submitted(rid, status_url, response_url) -> None:
            request["id"] = rid
            log({**base, "at": iso_instant(), "event": "submitted", "request_id": rid,
                 "status_url": status_url, "response_url": response_url})

        try:
            result = None
            key_of = (base["shot"], base["round"], base["model"], base["input_sha256"])
            earlier = pending.get((base["kind"],) + key_of)
            if earlier is None and base["kind"] != "sketches":
                earlier = pending.get(("media",) + key_of)
            if earlier and resend:
                # The user gave this request up. It is written down, then the shot is sent again.
                log({**base, "at": iso_instant(), "event": "abandoned", "request_id": earlier["request_id"]})
                earlier = None
            if earlier:
                # Sent by an earlier run and never saved. Ask for that one first.
                request["id"] = earlier["request_id"]
                status_url, response_url = queue_urls(the_plan["endpoint"], earlier["request_id"], earlier)
                with lock:
                    print(f"  found {job['shot']} already sent as {earlier['request_id']}, picking it up")
                try:
                    result = wait_for(earlier["request_id"], status_url, response_url, key)
                    log({**base, "at": iso_instant(), "event": "resumed", "request_id": earlier["request_id"]})
                except Ended as gone:
                    # fal says it failed, or no longer knows it. Nothing was delivered, so it is sent again.
                    # Any other problem (a wrong key, no connection) leaves it open for the next run.
                    log({**base, "at": iso_instant(), "event": "failed", "request_id": earlier["request_id"], "error": str(gone)})
                    request["id"] = None
            if result is None:
                result = run_request(the_plan["endpoint"], key, job["input"], submitted)
            url, kind = result_url(result)
            path = download(url, job["dest"], kind)
            # Made again in another format: the picture it replaces would be a second one for the
            # shot. Only the file the plan set out to replace goes, and only if it is still that file
            # and nobody reviewed it while this one was being made.
            old, was = job.get("replaces") or (None, None)
            same_kind = old and (old.suffix.lstrip(".").lower() in CLIP_EXTS) == (path.suffix.lstrip(".").lower() in CLIP_EXTS)
            reviews = {"frames": "critiques", "sketches": "critiques/sketches"}.get(the_plan["kind"])
            seen = reviews and (out_dir / reviews / f"round-{job['round']}" / f"{job['shot']}.critique.json").exists()
            if same_kind and not seen and own_file(out_dir, old) and not old.samefile(path) and sha256_file(old) == was:
                old.unlink()
            log({**base, "at": iso_instant(), "event": "saved", "request_id": request["id"],
                 "path": str(path.relative_to(out_dir)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
            with lock:
                print(f"  saved {path.relative_to(out_dir)}")
            return (job["shot"], None)
        except Stop as err:
            entry = {**base, "at": iso_instant(), "event": "failed", "error": str(err)}
            if request["id"]:
                entry["request_id"] = request["id"]
                # The request stays open unless fal itself said it is over. A lost
                # connection, a busy reply or a refused key says nothing about the request.
                entry["resumable"] = not isinstance(err, Ended)
            log(entry)
            hint = "" if not entry.get("resumable") or PICK_UP in str(err) else f" Request {request['id']} is still open. {PICK_UP}"
            with lock:
                print(f"  FAIL  {job['shot']}: {err}{hint}")
            return (job["shot"], str(err))
        except Exception as err:  # one shot's surprise must not stop the others mid-flight
            log({**base, "at": iso_instant(), "event": "failed", "error": f"{type(err).__name__}: {err}",
                 **({"request_id": request["id"], "resumable": True} if request["id"] else {})})
            with lock:
                print(f"  FAIL  {job['shot']}: {type(err).__name__}: {err}")
            return (job["shot"], str(err))

    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            results = list(pool.map(one, the_plan["jobs"]))
    finally:
        handle.close()
    failed = [shot for shot, err in results if err]
    made = len(results) - len(failed)
    what = {"clips": "clip", "sketches": "sketch", "frames": "frame"}[the_plan["kind"]]
    print(f"  {made} {what}{'' if made == 1 else ('es' if what == 'sketch' else 's')} saved" + (f", {len(failed)} failed" if failed else "") + ".")
    return 1 if failed else 0


def list_models(words: str) -> int:
    doc = http(f"{API}/models?keywords={urllib.parse.quote(words)}&limit=20")
    items = doc.get("items") or []
    if not items:
        print(f"  fal lists no model for '{words}'.")
        return 0
    for item in items:
        print(f"  {item.get('id', ''):58} {item.get('category', '')}")
    print("\n  Use one with: sk generate output/ --model <id> --prompts <generator>")
    return 0


# --------------------------------------------------------------------------
# Selftest: a fake fal on localhost, so nothing is spent and no key is needed
# --------------------------------------------------------------------------

def selftest() -> int:
    global QUEUE, API, POLL_PAUSE, DOWNLOAD_PAUSE, MAX_DOWNLOAD_BYTES
    import shutil
    import tempfile
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from _shotkit import REPO_ROOT

    worked = REPO_ROOT / "skills" / "visual-asset-critic" / "examples" / "worked-run"
    png = (worked / "frames" / "round-1" / "shot_01.png").read_bytes()
    seen: list[dict] = []
    polls = {"n": 0}
    flaky = {"n": 0}
    busy = {"n": 0}
    broken_file = {"on": False}
    landed = {"n": 0}

    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, payload, kind="application/json", status=200):
            body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            base = f"http://127.0.0.1:{self.server.server_address[1]}"
            if "/openapi/" in self.path:
                video = "video" in self.path
                props = {"prompt": {"type": "string"}}
                required = ["prompt"]
                if video:
                    props.update({"start_image_url": {"type": "string"}, "tail_image_url": {"type": "string"},
                                  "duration": {"type": "string", "enum": ["3", "5", "10"]},
                                  "generate_audio": {"type": "boolean"}})
                else:
                    props.update({"image_size": {"anyOf": [{"enum": ["portrait_16_9", "landscape_16_9"]}]},
                                  "num_images": {"type": "integer"}, "seed": {"type": "integer"},
                                  "output_format": {"enum": ["jpeg", "png"]}})
                    if "edit" in self.path:
                        props["image_urls"] = {"type": "array", "maxItems": 2}
                        required = ["prompt", "image_urls"]
                        props["resolution"] = {"type": "string", "enum": ["1k", "2k"]}
                        props["safety_tolerance"] = {"type": "string", "enum": ["1", "2", "6"]}
                        props["quality"] = {"type": "string", "enum": ["low", "high"]}
                self.reply({"components": {"schemas": {"XInput": {"properties": props, "required": required}}}})
            elif self.path == "/moved":
                self.send_response(302)
                self.send_header("Location", base + "/landed")
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif self.path == "/landed":
                landed["n"] += 1
                self.reply({"status": "COMPLETED"})
            elif self.path.endswith("/status"):
                if self.headers.get("Authorization") != "Key test-key":
                    self.reply({"detail": "bad key"}, status=401)
                    return
                if "req-dead" in self.path:
                    self.reply({"status": "FAILED"})
                    return
                if busy["n"] > 0:
                    busy["n"] -= 1
                    self.reply({"detail": "busy"}, status=502)
                    return
                if flaky["n"] > 0:
                    flaky["n"] -= 1
                    self.reply(b"<html>busy</html>", "text/html")
                    return
                polls["n"] += 1
                self.reply({"status": "COMPLETED" if polls["n"] > 1 else "IN_PROGRESS"})
            elif "/requests/" in self.path and "req-unprocessable" in self.path:
                self.reply({"detail": "the prompt was refused"}, status=422)
            elif "/requests/" in self.path and "req-oddshape" in self.path:
                self.reply({"audio": {"url": base + "/file.wav"}})
            elif "/requests/" in self.path:
                if "video" in self.path:
                    self.reply({"video": {"url": base + "/file.mp4"}})
                else:
                    self.reply({"images": [{"url": base + "/file.png"}]})
            elif self.path == "/file.png":
                if broken_file["on"]:
                    self.reply(b"no", "text/plain", 500)
                    return
                self.reply(png, "image/png")
            elif self.path == "/file.mp4":
                self.reply(b"\x00\x00\x00\x18ftypmp42", "video/mp4")
            else:
                self.reply({"error": "no"}, status=404)

        def do_POST(self):
            if self.headers.get("Authorization") != "Key test-key":
                self.reply({"detail": "bad key"}, status=401)
                return
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            seen.append({"path": self.path, "body": body})
            base = f"http://127.0.0.1:{self.server.server_address[1]}"
            rid = f"req-{len(seen)}"
            self.reply({"request_id": rid, "status_url": f"{base}{self.path}/requests/{rid}/status",
                        "response_url": f"{base}{self.path}/requests/{rid}"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    real_queue, real_api, real_pauses, real_cap = QUEUE, API, (POLL_PAUSE, DOWNLOAD_PAUSE), MAX_DOWNLOAD_BYTES
    QUEUE, API = base, base
    POLL_PAUSE, DOWNLOAD_PAUSE = 0.01, 0.01
    checks: list[tuple[str, bool]] = []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "run"
            shutil.copytree(worked, run)
            # round 2 of shot_02 is reviewed; round 1 of shot_01 is reviewed too.
            reviewed = plan(run, "test/image", "flux", None, replace=True)
            checks.append(("a reviewed frame is never regenerated", not reviewed["jobs"] and len(reviewed["skipped"]) == 2))

            stray = Path(tmp) / "stray"
            shutil.copytree(run, stray)
            (stray / "prompts/round-3").mkdir()
            shutil.copy(stray / "prompts/round-1/flux.txt", stray / "prompts/round-3/flux.txt")
            held_back = plan(stray, "test/image", "flux", None, replace=False)
            checks.append(("a stray later prompt does not pay for an accepted frame again",
                           not held_back["jobs"] and all("accepted" in why for _, why in held_back["skipped"])))
            checks.append(("and --replace still makes it", len(plan(stray, "test/image", "flux", None, replace=True)["jobs"]) == 2))

            shutil.rmtree(run / "critiques")
            kept = plan(run, "test/image", "flux", None, replace=False)
            checks.append(("a shot that has a frame is skipped", not kept["jobs"]))

            shutil.rmtree(run / "frames")
            fresh = plan(run, "test/image", "flux", None, replace=False)
            job = {j["shot"]: j for j in fresh["jobs"]}
            checks.append(("plans one job per shot with a prompt", sorted(job) == ["shot_01", "shot_02"]))
            checks.append(("sends the newest prompt, from the revision round", job["shot_02"]["round"] == 2
                           and job["shot_02"]["prompt"].startswith("Medium close-up")))
            checks.append(("a prompt carries no comment line", "#" not in job["shot_01"]["prompt"]))
            checks.append(("maps 9:16 to the model's own size name", job["shot_01"]["input"].get("image_size") == "portrait_16_9"))
            checks.append(("asks for one PNG", job["shot_01"]["input"].get("num_images") == 1
                           and job["shot_01"]["input"].get("output_format") == "png"))
            checks.append(("leaves out inputs the model does not list", "aspect_ratio" not in job["shot_01"]["input"]))

            # a prompt written to go with pictures is not sent as text alone
            needs = Path(tmp) / "needs-pictures"
            shutil.copytree(run, needs)
            first = needs / "prompts" / "round-1" / "flux.txt"
            first.write_text(re.sub(r"(?m)^(#\s*shot_01\b.*)$", r"\1\n# refs: locks/lock_founder.png",
                                    first.read_text(), count=1))
            held = plan(needs, "test/image", "flux", None, replace=False)
            checks.append(("a prompt that lists pictures under '# refs:' is not sent as text alone",
                           "shot_01" not in {j["shot"] for j in held["jobs"]}
                           and any(sid == "shot_01" and "refs" in why for sid, why in held["skipped"])))

            # the same prompt, to a model that takes reference pictures: sent with them
            (needs / "locks").mkdir(exist_ok=True)
            (needs / "locks" / "lock_founder.png").write_bytes(png)
            sent = plan(needs, "test/edit", "flux", {"shot_01"}, replace=False)
            urls = sent["jobs"][0]["input"].get("image_urls") if sent["jobs"] else None
            checks.append(("a prompt that lists a picture is sent with that picture",
                           isinstance(urls, list) and len(urls) == 1 and urls[0].startswith("data:image/png;base64,")
                           and base64.b64decode(urls[0].split(",", 1)[1]) == png))

            first.write_text(re.sub(r"(?m)^(# refs: .*)$", r"\1\n# params: resolution=2k", first.read_text(), count=1))
            sized = plan(needs, "test/edit", "flux", {"shot_01"}, replace=False)["jobs"][0]["input"]
            first.write_text(first.read_text().replace("resolution=2k", "resolution=8k, prompt=other"))
            unsized = plan(needs, "test/edit", "flux", {"shot_01"}, replace=False)["jobs"][0]["input"]
            checks.append(("a setting the params line names is sent when the model lists that value",
                           sized.get("resolution") == "2k" and "resolution" not in unsized
                           and unsized["prompt"] != "other"))
            first.write_text(first.read_text().replace("resolution=8k, prompt=other", "resolution=2k, safety_tolerance=6, quality=high"))
            loosened = plan(needs, "test/edit", "flux", {"shot_01"}, replace=False)["jobs"][0]["input"]
            checks.append(("a prompt file cannot turn a safety setting down or pick a dearer tier",
                           loosened.get("resolution") == "2k" and "safety_tolerance" not in loosened and "quality" not in loosened))

            def refused(ref: str) -> str | None:
                first.write_text(re.sub(r"(?m)^# refs: .*$", "# refs: " + ref, first.read_text(), count=1))
                held = plan(needs, "test/edit", "flux", {"shot_01"}, replace=False)
                return None if held["jobs"] else next((why for sid, why in held["skipped"] if sid == "shot_01"), "")

            outside_pic = Path(tmp) / "outside.png"
            outside_pic.write_bytes(png)
            (needs / ".env").write_text("FAL_KEY=secret\n")
            (needs / "locks" / "notes.txt").write_text("not a picture\n")
            (needs / "locks" / "out.png").symlink_to(outside_pic)
            checks.append(("a picture outside the run folder is never sent", bool(refused("../outside.png"))))
            checks.append(("an absolute path is never sent", bool(refused(str(outside_pic)))))
            checks.append(("a hidden file is never sent", bool(refused(".env"))))
            (needs / ".secret.png").write_bytes(png)
            (needs / "locks" / "plain.png").symlink_to(needs / ".secret.png")
            checks.append(("a hidden picture is never sent", bool(refused(".secret.png"))))
            checks.append(("a link in the folder to a hidden picture is never sent", bool(refused("locks/plain.png"))))
            checks.append(("a link out of the run folder is never sent", bool(refused("locks/out.png"))))
            checks.append(("a file that is not a picture is never sent", "not a picture" in (refused("locks/notes.txt") or "")))
            checks.append(("a missing picture holds the shot back", bool(refused("locks/nobody.png"))))
            checks.append(("one bad picture holds back the whole shot, not only that picture",
                           bool(refused("locks/lock_founder.png, ../outside.png"))))
            checks.append(("more pictures than the model takes holds the shot back",
                           "at most 2" in (refused("locks/lock_founder.png, locks/lock_founder.png, locks/lock_founder.png") or "")))

            # a model that edits pictures, sent a prompt with none: held back, not refused by fal
            words_only = Path(tmp) / "words-only"
            shutil.copytree(run, words_only)
            held_back = plan(words_only, "test/edit", "flux", {"shot_01"}, replace=False)
            checks.append(("a prompt with no pictures is not sent to a model that needs them",
                           not held_back["jobs"] and any("needs reference pictures" in why for _, why in held_back["skipped"])))

            # sketches: their own prompts, their own folder, their own reviews
            sk = Path(tmp) / "sketching"
            shutil.copytree(run, sk)
            (sk / "prompts" / "sketches" / "round-1").mkdir(parents=True)
            (sk / "prompts" / "sketches" / "round-1" / "flux.txt").write_text(
                "# shot_01\nA rough pencil storyboard sketch of the founder at the bench.\n")
            drawn = plan(sk, "test/image", "flux", None, replace=False, sketches=True)
            checks.append(("--sketches sends the sketch prompts and saves to sketches/round-N",
                           [j["shot"] for j in drawn["jobs"]] == ["shot_01"] and drawn["kind"] == "sketches"
                           and drawn["jobs"][0]["dest"] == sk / "sketches" / "round-1" / "shot_01"
                           and drawn["jobs"][0]["prompt"].startswith("A rough pencil")))
            (sk / "sketches" / "round-1").mkdir(parents=True)
            (sk / "sketches" / "round-1" / "shot_01.png").write_bytes(png)
            (sk / "critiques" / "sketches" / "round-1").mkdir(parents=True)
            (sk / "critiques" / "sketches" / "round-1" / "shot_01.critique.json").write_text('{"verdict": "ACCEPT"}')
            kept_sketch = plan(sk, "test/image", "flux", None, replace=True, sketches=True)
            checks.append(("a reviewed sketch is never made again", not kept_sketch["jobs"]))
            no_clip = None
            try:
                plan(sk, "test/video", "flux", None, replace=False, sketches=True)
            except Stop as err:
                no_clip = str(err)
            checks.append(("a video model cannot make sketches", bool(no_clip) and "picture" in no_clip))
            # an approved sketch is not made again in a later round without --replace
            (sk / "prompts" / "sketches" / "round-2").mkdir()
            (sk / "prompts" / "sketches" / "round-2" / "flux.txt").write_text("# shot_01\nA rough pencil sketch, again.\n")
            later = plan(sk, "test/image", "flux", None, replace=False, sketches=True)
            forced_later = plan(sk, "test/image", "flux", None, replace=True, sketches=True)
            checks.append(("a sketch approved in an earlier round is not made again without --replace",
                           not later["jobs"] and any("approved in an earlier round" in why for _, why in later["skipped"])
                           and [j["shot"] for j in forced_later["jobs"]] == ["shot_01"]))
            # a sketch round folder that links to another folder inside the run is refused
            shutil.rmtree(sk / "prompts" / "sketches" / "round-2")
            shutil.rmtree(sk / "critiques" / "sketches")
            shutil.rmtree(sk / "sketches")
            (sk / "sketches").mkdir()
            (sk / "frames" / "round-1").mkdir(parents=True, exist_ok=True)
            (sk / "sketches" / "round-1").symlink_to(sk / "frames" / "round-1")
            crossed = plan(sk, "test/image", "flux", None, replace=True, sketches=True)
            checks.append(("a sketch round folder that links to the frames is never written to",
                           not crossed["jobs"] and any("link to another folder" in why for _, why in crossed["skipped"])))

            bad = None
            try:
                run_request("test/image", "wrong", {"prompt": "x"}, lambda *sent: None)
            except Stop as err:
                bad = str(err)
            checks.append(("a refused key is reported plainly", bad is not None and "refused the key" in bad))

            status = execute(run, fresh, "test-key", workers=2)
            saved = sorted(p.name for p in (run / "frames").rglob("*.png"))
            log = [json.loads(line) for line in (run / "generations.jsonl").read_text().splitlines()]
            checks.append(("saves each frame where the board looks", status == 0
                           and (run / "frames/round-1/shot_01.png").exists()
                           and (run / "frames/round-2/shot_02.png").exists() and len(saved) == 2))
            remade = Path(tmp) / "remade"
            shutil.copytree(run, remade)
            (remade / "frames/round-1/shot_01.png").rename(remade / "frames/round-1/shot_01.webp")
            again = plan(remade, "test/image", "flux", {"shot_01"}, replace=True)
            execute(remade, again, "test-key", workers=1)
            checks.append(("a frame made again in another format leaves one picture, not two",
                           [p.name for p in (remade / "frames/round-1").glob("shot_01.*")] == ["shot_01.png"]))
            dropped = Path(tmp) / "dropped"
            shutil.copytree(run, dropped)
            (dropped / "frames/round-1/shot_01.png").unlink()
            open_plan = plan(dropped, "test/image", "flux", {"shot_01"}, replace=False)
            (dropped / "frames/round-1/shot_01.webp").write_bytes(b"dropped in while it ran")
            execute(dropped, open_plan, "test-key", workers=1)
            checks.append(("a picture dropped in while a request ran is not cleared away",
                           (dropped / "frames/round-1/shot_01.webp").exists()))
            midway = Path(tmp) / "midway"
            shutil.copytree(run, midway)
            (midway / "frames/round-1/shot_01.png").rename(midway / "frames/round-1/shot_01.webp")
            shutil.rmtree(midway / "critiques", ignore_errors=True)
            redo = plan(midway, "test/image", "flux", {"shot_01"}, replace=True)
            (midway / "critiques/round-1").mkdir(parents=True)
            (midway / "critiques/round-1/shot_01.critique.json").write_text("{}")
            execute(midway, redo, "test-key", workers=1)
            checks.append(("nor is a picture that was reviewed while its remake ran",
                           bool(redo["jobs"]) and (midway / "frames/round-1/shot_01.webp").exists()))
            checks.append(("logs the request id on submit and the hash on save",
                           sum(1 for e in log if e["event"] == "submitted" and e.get("request_id")) == 2
                           and sum(1 for e in log if e["event"] == "saved" and len(e.get("sha256", "")) == 64) == 2))
            checks.append(("the key is never written to the log", "test-key" not in (run / "generations.jsonl").read_text()))

            clips = plan(run, "test/video", "flux", {"shot_02"}, replace=False)
            sent = clips["jobs"][0]["input"]

            # The prompt names its start frame under `# refs:`, as visual-prompt-forge asks.
            named = Path(tmp) / "named-start"
            shutil.copytree(run, named)
            motion = named / "prompts" / "round-2" / "revised-flux.txt"
            body = motion.read_text()

            def clip_with(refs: str) -> dict:
                motion.write_text(re.sub(r"(?m)^(#.*\bshot_02\b.*)$", r"\1\n# refs: " + refs, body, count=1))
                return plan(named, "test/video", "flux", {"shot_02"}, replace=False)

            newest = str(newest_frame(named, "shot_02").relative_to(named))
            named_plan = clip_with(newest)
            checks.append(("a clip whose prompt names its own frame under '# refs:' is made, from that frame",
                           len(named_plan["jobs"]) == 1 and named_plan["jobs"][0]["input"] == sent
                           and named_plan["jobs"][0]["refs"] == []))
            (named / "frames" / "round-9").mkdir()
            shutil.copy(named / newest, named / "frames" / "round-9" / Path(newest).name)
            checks.append(("a clip whose prompt names an older frame of its shot is held back",
                           "newest frame" in dict(clip_with(newest)["skipped"]).get("shot_02", "")))
            shutil.rmtree(named / "frames" / "round-9")
            (named / "locks").mkdir(exist_ok=True)
            shutil.copy(named / newest, named / "locks" / "lock_founder.png")
            checks.append(("a clip whose prompt lists a lock picture as well is held back, not sent without it",
                           "one picture" in dict(clip_with(newest + ", locks/lock_founder.png")["skipped"]).get("shot_02", "")))
            shutil.copy(named / newest, named / "frames" / "round-1" / "moodboard.png")
            checks.append(("a clip whose prompt names another shot's frame, or a stray picture, is held back",
                           all(not clip_with(ref)["jobs"] for ref in ("frames/round-1/shot_01.png", "frames/round-1/moodboard.png"))))
            checks.append(("a clip whose named frame is not on disk is held back",
                           "not a file" in dict(clip_with("frames/round-1/shot_77.png")["skipped"]).get("shot_02", "")))
            checks.append(("a video model starts from the shot's frame", str(sent.get("start_image_url", "")).startswith("data:image/png;base64,")))
            checks.append(("and gets the shortest length that covers the shot", sent.get("duration") == "5"))
            checks.append(("a clip is silent when the plan does not ask for sound", sent.get("generate_audio") is False))
            pinned = (run / "shots.json").read_bytes()
            asked = plan(run, "test/video", "flux", {"shot_02"}, replace=False, sound=True)["jobs"][0]["input"]
            checks.append(("--sound asks for sound without touching the pinned shots.json",
                           asked.get("generate_audio") is True and (run / "shots.json").read_bytes() == pinned))
            execute(run, clips, "test-key", workers=1)
            checks.append(("saves the clip beside the frames", (run / "clips/round-2/shot_02.mp4").exists()))

            # your own media, and a bridge between two shots
            doc = json.loads((run / "shots.json").read_text())
            by_id = {s["id"]: s for s in doc["shots"]}
            by_id["shot_01"]["source"] = {"type": "own", "media": "m01"}
            by_id["shot_02"]["source"] = {"type": "generate", "why": "joins the two", "start": "shot_01", "end": "shot_01"}
            (run / "shots.json").write_text(json.dumps(doc))
            (run / "media/ends").mkdir(parents=True)
            (run / "media/ends/shot_01.jpg").write_bytes(b"\xff\xd8last")
            (run / "frames/round-1/shot_01.png").unlink()
            own = plan(run, "test/image", "flux", {"shot_01"}, replace=True)
            checks.append(("a shot on your own media is never generated", not own["jobs"] and "your own media" in own["skipped"][0][1]))
            (run / "frames/round-1/shot_01.png").write_bytes(png)
            bridge = plan(run, "test/video", "flux", {"shot_02"}, replace=True)["jobs"][0]["input"]
            checks.append(("a bridge starts on the last frame of one shot", bridge.get("start_image_url", "").startswith("data:image/jpeg;base64,")))
            line = run / "prompts/round-2/revised-flux.txt"
            plain = line.read_text()
            line.write_text(re.sub(r"(?m)^(#.*\bshot_02\b.*)$", r"\1\n# refs: frames/round-1/shot_01.png", plain, count=1))
            listed = plan(run, "test/video", "flux", {"shot_02"}, replace=True)["jobs"]
            line.write_text(plain)
            checks.append(("a bridge may name the stills of its two shots, and still starts on the kept last frame",
                           bool(listed) and listed[0]["input"] == bridge))
            checks.append(("and ends on the first frame of the next", bridge.get("tail_image_url", "").startswith("data:image/png;base64,")))

            doc["project"]["audio"] = {"music": None, "sfx": None, "clips_have_sound": True}
            (run / "shots.json").write_text(json.dumps(doc))
            loud = plan(run, "test/video", "flux", {"shot_02"}, replace=True)["jobs"][0]["input"]
            checks.append(("a clip carries sound only when project.audio.clips_have_sound is true",
                           loud.get("generate_audio") is True))
            still = plan(run, "test/image", "flux", {"shot_02"}, replace=True)["jobs"]
            checks.append(("and a still is never asked for sound", bool(still) and "generate_audio" not in still[0]["input"]))

            # A shot is sent to fal once. What follows is every way a run can be cut off
            # after the request went out, and what the next run does about it.
            def clean_run(name: str) -> tuple[Path, dict]:
                folder = Path(tmp) / name
                shutil.copytree(worked, folder)
                shutil.rmtree(folder / "critiques")
                shutil.rmtree(folder / "frames")
                return folder, plan(folder, "test/image", "flux", {"shot_01"}, replace=False)

            def sent(the_plan: dict) -> dict:
                job = the_plan["jobs"][0]
                return {"shot": "shot_01", "round": job["round"], "model": "test/image",
                        "input_sha256": hashlib.sha256(json.dumps(job["input"], sort_keys=True).encode("utf-8")).hexdigest()}

            def open_request(folder: Path, the_plan: dict, rid: str, failures: int = 1, **changed) -> None:
                line = {**sent(the_plan), **changed}
                lines = [{**line, "event": "submitted", "request_id": rid,
                          "status_url": f"{base}/test/image/requests/{rid}/status",
                          "response_url": f"{base}/test/image/requests/{rid}"}]
                lines += [{**line, "event": "failed", "request_id": rid, "resumable": True, "error": "lost the connection"}] * failures
                (folder / "generations.jsonl").write_text("".join(json.dumps(entry) + "\n" for entry in lines))

            def quiet(the_folder: Path, the_plan: dict, the_key: str) -> int:
                """Run a job that is meant to fail, without printing its FAIL line into the check's output."""
                import contextlib
                import io
                with contextlib.redirect_stdout(io.StringIO()):
                    return execute(the_folder, the_plan, the_key, workers=1)

            def events_loose(folder: Path) -> list[dict]:
                found = []
                for line in (folder / "generations.jsonl").read_text().splitlines():
                    try:
                        found.append(json.loads(line))
                    except ValueError:
                        pass
                return found

            def events(folder: Path) -> list[dict]:
                return [json.loads(line) for line in (folder / "generations.jsonl").read_text().splitlines()]

            again, redo = clean_run("again")
            open_request(again, redo, "req-earlier")
            posts = len(seen)
            picked = execute(again, redo, "test-key", workers=1)
            checks.append(("a request that was sent and not saved is picked up by its id, not sent again",
                           picked == 0 and len(seen) == posts and (again / "frames/round-1/shot_01.png").exists()
                           and any(e["event"] == "resumed" and e["request_id"] == "req-earlier" for e in events(again))))

            blip, blip_plan = clean_run("blip")
            flaky["n"], busy["n"] = 2, 2
            posts = len(seen)
            checks.append(("status checks that come back unreadable or busy are tried again, and the request is sent once",
                           execute(blip, blip_plan, "test-key", workers=1) == 0 and len(seen) == posts + 1
                           and flaky["n"] == 0 and busy["n"] == 0))

            lost, lost_plan = clean_run("lost")
            flaky["n"] = 99
            posts = len(seen)
            gave_up = quiet(lost, lost_plan, "test-key")
            flaky["n"] = 0
            last = events(lost)[-1]
            back = execute(lost, lost_plan, "test-key", workers=1)
            checks.append(("when fal cannot be reached the request stays open, and the next run picks it up",
                           gave_up == 1 and last["event"] == "failed" and last["resumable"] is True and bool(last.get("request_id"))
                           and back == 0 and len(seen) == posts + 1 and (lost / "frames/round-1/shot_01.png").exists()))

            keyed, keyed_plan = clean_run("keyed")
            open_request(keyed, keyed_plan, "req-keyed")
            posts = len(seen)
            wrong = quiet(keyed, keyed_plan, "wrong")
            still_open = len(pending_requests(keyed / "generations.jsonl")) == 1
            right = execute(keyed, keyed_plan, "test-key", workers=1)
            checks.append(("a wrong key while picking a request up leaves it open, and it is not sent again",
                           wrong == 1 and still_open and right == 0 and len(seen) == posts))

            fetched, fetched_plan = clean_run("fetched")
            broken_file["on"] = True
            posts = len(seen)
            no_file = quiet(fetched, fetched_plan, "test-key")
            broken_file["on"] = False
            got_file = execute(fetched, fetched_plan, "test-key", workers=1)
            checks.append(("a result that would not download is fetched again, not made again",
                           no_file == 1 and got_file == 0 and len(seen) == posts + 1 and (fetched / "frames/round-1/shot_01.png").exists()))

            dead, dead_plan = clean_run("dead")
            open_request(dead, dead_plan, "req-dead")
            posts = len(seen)
            checks.append(("a request fal says failed is sent again, once",
                           execute(dead, dead_plan, "test-key", workers=1) == 0 and len(seen) == posts + 1))

            other, other_plan = clean_run("other")
            open_request(other, other_plan, "req-other", input_sha256="0" * 64)
            posts = len(seen)
            checks.append(("an open request for a different size, seed or frame is not taken for this one",
                           execute(other, other_plan, "test-key", workers=1) == 0 and len(seen) == posts + 1
                           and not any(e["event"] == "resumed" for e in events(other))))

            # a link planted where the download is written first is never followed
            planted, planted_plan = clean_run("planted")
            victim = Path(tmp) / "victim.txt"
            victim.write_text("KEEP\n")
            (planted / "frames" / "round-1").mkdir(parents=True)
            for ext in ("png", "jpg", "webp"):
                (planted / "frames" / "round-1" / f"shot_01.{ext}.part").symlink_to(victim)
            planted_ok = execute(planted, planted_plan, "test-key", workers=1) == 0
            checks.append(("a saved result is readable like any other file in the folder",
                           (planted / "frames/round-1/shot_01.png").stat().st_mode & 0o777 == 0o666 & ~_UMASK))
            checks.append(("a link planted at the download's temporary name is never written through",
                           planted_ok and victim.read_bytes() == b"KEEP\n" and (planted / "frames/round-1/shot_01.png").read_bytes() == png))
            # an open sketch request is never picked up and saved as a frame
            crossed_kind, crossed_plan = clean_run("crossed-kind")
            open_request(crossed_kind, crossed_plan, "req-sketch", kind="sketches")
            posts = len(seen)
            checks.append(("an open sketch request is never picked up as a frame",
                           execute(crossed_kind, crossed_plan, "test-key", workers=1) == 0 and len(seen) == posts + 1
                           and not any(e["event"] == "resumed" for e in events(crossed_kind))))
            # a log that is a link out of the folder is refused before anything is sent
            linked_log, linked_log_plan = clean_run("linked-log")
            outside_log = Path(tmp) / "outside-log.txt"
            outside_log.write_text("KEEP\n")
            (linked_log / "generations.jsonl").symlink_to(outside_log)
            posts = len(seen)
            refused_log = None
            try:
                execute(linked_log, linked_log_plan, "test-key", workers=1)
            except Stop as err:
                refused_log = str(err)
            checks.append(("a log that is a link is refused and nothing is sent",
                           bool(refused_log) and len(seen) == posts and outside_log.read_text() == "KEEP\n"))
            # an open request is never let go on its own, however many runs fail to bring it back
            stuck, stuck_plan = clean_run("stuck")
            open_request(stuck, stuck_plan, "req-stuck", failures=9)
            checks.append(("a request stays open however many runs fail to bring it back",
                           len(pending_requests(stuck / "generations.jsonl")) == 1))
            posts = len(seen)
            resent = execute(stuck, stuck_plan, "test-key", workers=1, resend=True)
            checks.append(("--resend gives the open request up, says so in the log, and sends the shot once",
                           resent == 0 and len(seen) == posts + 1
                           and any(e["event"] == "abandoned" and e["request_id"] == "req-stuck" for e in events(stuck))
                           and pending_requests(stuck / "generations.jsonl") == {}))

            # fal reports a failed generation as a finished request whose result is an error
            errored, errored_plan = clean_run("errored")
            open_request(errored, errored_plan, "req-unprocessable")
            posts = len(seen)
            checks.append(("a finished request whose result is an error is over, and the shot is sent again once",
                           execute(errored, errored_plan, "test-key", workers=1) == 0 and len(seen) == posts + 1))

            # a result in a shape this tool cannot save is paid for, so it is not sent again on its own
            odd, odd_plan = clean_run("odd")
            open_request(odd, odd_plan, "req-oddshape")
            posts = len(seen)
            first_try = quiet(odd, odd_plan, "test-key")
            second_try = quiet(odd, odd_plan, "test-key")
            checks.append(("a result this tool cannot save is not sent again on its own",
                           first_try == 1 and second_try == 1 and len(seen) == posts
                           and len(pending_requests(odd / "generations.jsonl")) == 1))

            # the same shot id twice in a plan is one request
            twice, _ = clean_run("twice")
            twice_doc = json.loads((twice / "shots.json").read_text())
            twice_doc["shots"].append(dict(twice_doc["shots"][0]))
            (twice / "shots.json").write_text(json.dumps(twice_doc))
            twice_plan = plan(twice, "test/image", "flux", {"shot_01"}, replace=False)
            checks.append(("a shot id that is in the plan twice is planned once", len(twice_plan["jobs"]) == 1))

            # a log that cannot be written stops the run before anything is sent
            sealed, sealed_plan = clean_run("sealed")
            (sealed / "generations.jsonl").mkdir()
            posts = len(seen)
            no_log = None
            try:
                execute(sealed, sealed_plan, "test-key", workers=1)
            except Stop as err:
                no_log = str(err)
            checks.append(("a log that cannot be written stops the run before anything is sent",
                           no_log is not None and "Nothing was sent" in no_log and len(seen) == posts))

            # a log line cut short does not swallow the next one
            torn, torn_plan = clean_run("torn")
            (torn / "generations.jsonl").write_text('{"shot": "shot_01", "event": "subm')
            execute(torn, torn_plan, "test-key", workers=1)
            checks.append(("a log line cut short by an earlier run does not swallow the next line",
                           sum(1 for e in events_loose(torn) if e.get("event") == "submitted") == 1
                           and sum(1 for e in events_loose(torn) if e.get("event") == "saved") == 1))

            # two runs at once on one folder: the second is refused
            try:
                import fcntl
                held = (torn / "generations.jsonl").open("a")
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                posts = len(seen)
                busy_folder = None
                try:
                    execute(torn, torn_plan, "test-key", workers=1)
                except Stop as err:
                    busy_folder = str(err)
                held.close()
                checks.append(("a second run on a folder that is already generating sends nothing",
                               busy_folder is not None and "another sk generate" in busy_folder and len(seen) == posts))
            except ImportError:
                pass

            pinned_urls = queue_urls("test/image", "r 1/..", {"status_url": "https://evil.test/status",
                                                               "response_url": "https://evil.test/result"})
            kept_urls = queue_urls("test/image/v2", "r1", {"status_url": f"{base}/test/image/requests/r1/status",
                                                           "response_url": f"{base}/test/image/requests/r1"})
            other_urls = queue_urls("test/image", "r1", {"status_url": f"{base}/other/app/requests/r1/status",
                                                        "response_url": f"{base}/test/image/requests/r2"})
            checks.append(("the key only follows a status or result address on the queue's own host",
                           pinned_urls == (f"{base}/test/image/requests/r%201%2F../status", f"{base}/test/image/requests/r%201%2F..")))
            checks.append(("an address from a reply or the log is used only for this request id, under this model",
                           kept_urls == (f"{base}/test/image/requests/r1/status", f"{base}/test/image/requests/r1")
                           and other_urls == (f"{base}/test/image/requests/r1/status", f"{base}/test/image/requests/r1")))

            moved = None
            try:
                http(base + "/moved", "test-key")
            except Unreachable as err:
                moved = str(err)
            checks.append(("a request that carries the key does not follow a redirect", moved is not None and landed["n"] == 0))
            open_line = ""
            try:
                http("http://queue.evil.test/x", "test-key")
            except Unreachable:
                open_line = "it was sent"
            except Stop as err:
                open_line = str(err)
            checks.append(("the key is never sent over an open connection", "only sent over https" in open_line and "test-key" not in open_line))

            refused = None
            try:
                download("file:///etc/hosts", Path(tmp) / "stolen", "image")
            except Stop as err:
                refused = str(err)
            checks.append(("a result address that is not https is never opened",
                           refused is not None and "will not open" in refused and not list(Path(tmp).glob("stolen*"))))

            MAX_DOWNLOAD_BYTES = 10
            too_big = None
            try:
                download(base + "/file.png", Path(tmp) / "huge", "image")
            except Stop as err:
                too_big = str(err)
            MAX_DOWNLOAD_BYTES = real_cap
            checks.append(("a result over the size limit is not saved", too_big is not None and not list(Path(tmp).glob("huge*"))))

            # a frame that is a link out of the run folder still counts as the shot's frame,
            # so it is not paid for again and written through; it is only kept from being uploaded
            linked_run, _ = clean_run("linked")
            (Path(tmp) / "private.png").write_bytes(png)
            (linked_run / "frames" / "round-1").mkdir(parents=True)
            linked = True
            try:
                (linked_run / "frames" / "round-1" / "shot_01.png").symlink_to(Path(tmp) / "private.png")
            except OSError:
                linked = False  # no links on this system, so there is nothing to test
            relinked = plan(linked_run, "test/image", "flux", {"shot_01"}, replace=False)
            checks.append(("a frame that is a link out of the run folder is never uploaded",
                           not linked or newest_frame(linked_run, "shot_01") is None))
            if linked:
                keyed_run, _ = clean_run("own-key-file")
                (keyed_run / ".env").write_text("FAL_KEY=not-a-key\n")
                (keyed_run / "frames" / "round-1").mkdir(parents=True)
                (keyed_run / "frames" / "round-1" / "shot_01.png").symlink_to("../../.env")
                (keyed_run / "media" / "ends").mkdir(parents=True)
                (keyed_run / "media" / "ends" / "shot_01.jpg").symlink_to("../../.env")
                checks.append(("a frame that is a link to the run's own key file is never uploaded",
                               newest_frame(keyed_run, "shot_01") is None and bridge_frame(keyed_run, "shot_01", True) is None))
            forced = plan(linked_run, "test/image", "flux", {"shot_01"}, replace=True)
            checks.append(("and it is never made again over the file it points to, with or without --replace",
                           not linked or (not relinked["jobs"] and not forced["jobs"] and "link out of this folder" in forced["skipped"][0][1])))
            away = Path(tmp) / "away"
            away.mkdir()
            roomy, _ = clean_run("roomy")
            try:
                (roomy / "frames").mkdir()
                (roomy / "frames" / "round-1").symlink_to(away, target_is_directory=True)
                roomy_plan = plan(roomy, "test/image", "flux", {"shot_01"}, replace=False)
                checks.append(("a round folder that is a link out of the run folder is never written to",
                               not roomy_plan["jobs"] and "link out of this folder" in roomy_plan["skipped"][0][1]))
            except OSError:
                pass

            import contextlib
            import io
            limited, _ = clean_run("limited")

            def run_main(*flags: str) -> tuple[int, str]:
                said = io.StringIO()
                argv, sys.argv = sys.argv, ["generate.py", str(limited), "--model", "test/image", "--prompts", "flux", *flags]
                try:
                    with contextlib.redirect_stdout(said):
                        return main(), said.getvalue()
                finally:
                    sys.argv = argv

            posts = len(seen)
            over, over_said = run_main("--yes", "--max-jobs", "1")
            shown, shown_said = run_main("--max-jobs", "1")
            checks.append(("a run over --max-jobs sends nothing and says how many it would have sent",
                           over == 1 and len(seen) == posts and "limit is 1" in over_said))
            checks.append(("without --yes the plan is still shown, with the limit named",
                           shown == 0 and "over the limit of 1" in shown_said and "make     shot_01" in shown_said))

            unknown = None
            try:
                plan(run, "midjourney", None, None, replace=False)
            except Stop as err:
                unknown = str(err)
            checks.append(("an unmapped generator says so", unknown is not None and "not a generator" in unknown))
            checks.append(("parses a params line with commas in a value",
                           parse_params("seed=7, negative_prompt=text, logos, faces, ar=9:16")
                           == {"seed": "7", "negative_prompt": "text, logos, faces", "ar": "9:16"}))
    finally:
        QUEUE, API = real_queue, real_api
        POLL_PAUSE, DOWNLOAD_PAUSE = real_pauses
        MAX_DOWNLOAD_BYTES = real_cap
        server.shutdown()

    ok = True
    for label, passed in checks:
        print(f"  {'ok  ' if passed else 'FAIL'}  selftest: {label}")
        ok = ok and passed
    print()
    print("Selftest passed." if ok else "Selftest FAILED.")
    return 0 if ok else 1


def main() -> int:
    p = argparse.ArgumentParser(description="Make a storyboard's frames and clips on fal.ai.")
    p.add_argument("output_dir", nargs="?", type=Path, help="Folder that holds shots.json")
    p.add_argument("--model", help="A Shotkit generator name, or a fal model id")
    p.add_argument("--prompts", help="Which generator's prompt file to send (default: the model's own)")
    p.add_argument("--shots", help="Only these shots, comma separated: shot_02,shot_04")
    p.add_argument("--yes", action="store_true", help="Send the requests. Without it, only the plan is shown")
    p.add_argument("--replace", action="store_true", help="Make a shot again even if it has an unreviewed frame")
    p.add_argument("--resend", action="store_true",
                   help="Give up on a request an earlier run sent and never saved, and send the shot again. fal may bill both")
    p.add_argument("--sketches", action="store_true",
                   help="Make the sketches: send prompts/sketches/ and save to sketches/round-N/")
    p.add_argument("--sound", action="store_true",
                   help="Ask a video model that offers sound to add it. shots.json is left as it is")
    p.add_argument("--workers", type=int, default=3, help="Requests to run at once (default 3)")
    p.add_argument("--max-jobs", type=int, default=MAX_JOBS,
                   help=f"The most requests this run may send (default {MAX_JOBS}). fal bills each one")
    p.add_argument("--list", metavar="WORDS", help="Search fal's models and exit")
    p.add_argument("--selftest", action="store_true", help="Prove the tool's guarantees against a fake fal")
    args = p.parse_args()

    try:
        if args.selftest:
            return selftest()
        if args.list:
            return list_models(args.list)
        if args.output_dir is None or not args.model:
            p.error("give the output folder and --model, for example: output/ --model flux")
        out_dir: Path = args.output_dir
        if not (out_dir / "shots.json").exists():
            raise Stop(f"shots.json not found in {out_dir}")
        only = {s.strip() for s in args.shots.split(",") if s.strip()} if args.shots else None
        the_plan = plan(out_dir, args.model, args.prompts, only, args.replace, args.sound, args.sketches)

        what = "clip" if the_plan["video"] else "sketch" if args.sketches else "frame"
        count = len(the_plan["jobs"])
        print(f"  model    {the_plan['endpoint']}")
        print(f"  prompts  {the_plan['generator']}")
        for job in the_plan["jobs"]:
            print(f"  make     {job['shot']}  round {job['round']}  {describe(job)}")
        for shot, why in the_plan["skipped"]:
            print(f"  skip     {shot}  {why}")
        if not count:
            print(f"  Nothing to make.")
            return 0
        if not args.yes:
            print(f"\n  This would send {count} request{'' if count == 1 else 's'} to fal, one {what} each.")
            if count > args.max_jobs:
                print(f"  That is over the limit of {args.max_jobs} for one run. Name fewer shots with --shots, "
                      f"or add --max-jobs {count}.")
            print(f"  fal bills your account. The price is on https://fal.ai/models/{the_plan['endpoint']}")
            print("  Nothing was sent. Add --yes to run it.")
            return 0
        if count > args.max_jobs:
            raise Stop(f"this would send {count} requests and the limit is {args.max_jobs}. Nothing was sent. "
                       f"Name fewer shots with --shots, or raise the limit: --max-jobs {count}")
        key, key_from = find_key_and_source(out_dir.resolve())
        if not key:
            raise Stop("no fal key found. Set FAL_KEY, or put FAL_KEY=... in a .env file in this folder. "
                       "Get a key at https://fal.ai/dashboard/keys")
        print(f"\n  sending {count} request{'' if count == 1 else 's'} to fal")
        print(f"  key      from {key_from}")
        return execute(out_dir, the_plan, key, args.workers, resend=args.resend)
    except Stop as err:
        print(f"ERROR: {err}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
