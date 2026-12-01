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
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from _shotkit import IMAGE_EXTS, SHOT_ID_RE, inside, iso_instant, load_json, round_dirs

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
# How many runs in a row may fail to bring an open request back before it is let go.
PICKUP_TRIES = 3
# Seconds before the second status check, and between tries at a download.
POLL_PAUSE = 1.0
DOWNLOAD_PAUSE = 1.5

SHOT_HEADER = re.compile(r"^#\s*(?:revision\s+of\s+)?(shot_\d{2,3})\b", re.IGNORECASE)
MIME_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "video/mp4": "mp4"}
EXT_MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}

# The names fal models use for the picture a video starts from, most common first.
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
    if os.environ.get("FAL_KEY"):
        return os.environ["FAL_KEY"].strip()
    places = [Path.cwd() / ".env", TOOLS / ".env"]
    if project is not None:
        places[:0] = [project / ".env", project.parent / ".env"]
    for path in places:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            found = re.match(r"\s*(?:export\s+)?FAL_KEY\s*=\s*['\"]?([^'\"\s#]+)", line)
            if found:
                return found.group(1)
    return None


def http(url: str, key: str | None = None, body: dict | None = None, timeout: int = 60):
    headers = {"User-Agent": AGENT, "Accept": "application/json"}
    data = None
    if key:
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
            raise Stop("fal refused the key. Check FAL_KEY, and that the account has credit.") from None
        if err.code == 404:
            raise Ended(f"fal answered 404 for {where}: {detail}") from None
        if err.code in (408, 425, 429) or err.code >= 500 or 300 <= err.code < 400:
            # Busy, timed out, or sent elsewhere. None of these says the request is over.
            raise Unreachable(f"fal answered {err.code} for {where}: {detail}") from None
        raise Stop(f"fal answered {err.code} for {where}: {detail}") from None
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


def build_input(schema: dict, prompt: str, aspect: str, params: dict, frame: Path | None,
                seconds: float, end_frame: Path | None = None, sound: bool = False) -> dict:
    """Fill the inputs this model accepts. Anything it does not list is left out."""
    props = schema["properties"]
    body: dict = {}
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
    raise Ended("fal returned no image or video: " + json.dumps(result)[:300])


def same_host(url, base: str) -> bool:
    """Whether a URL fal sent back is on the queue this tool talks to."""
    if not isinstance(url, str):
        return False
    theirs, ours = urllib.parse.urlparse(url), urllib.parse.urlparse(base)
    return (theirs.scheme, theirs.netloc) == (ours.scheme, ours.netloc)


def queue_urls(endpoint: str, request_id: str, queued: dict) -> tuple[str, str]:
    """
    Where to ask about a request and where to fetch it. The key goes with both, so a
    URL from the reply is used only when it is on the queue's own host.
    """
    safe_id = urllib.parse.quote(str(request_id), safe="")
    status = queued.get("status_url")
    response = queued.get("response_url")
    if not same_host(status, QUEUE):
        status = f"{QUEUE}/{endpoint}/requests/{safe_id}/status"
    if not same_host(response, QUEUE):
        response = f"{QUEUE}/{endpoint}/requests/{safe_id}"
    return status, response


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
                return http(response_url, key)
            missed = 0
        except Unreachable as err:
            # One missed check is not a failed request. fal goes on working and billing.
            missed += 1
            if missed > POLL_RETRIES:
                raise Unreachable(f"{err}. Request {request_id} may still finish; run the same "
                                  f"command again to pick it up, it will not be sent twice.") from None
            state = ""
        if state in ("FAILED", "ERROR", "CANCELLED"):
            raise Ended(f"fal request {request_id} ended {state}: {json.dumps(status)[:300]}")
        if time.time() - started > wait:
            raise Unreachable(f"fal request {request_id} is still running after {wait}s. Run the same "
                              f"command again to pick it up, it will not be sent twice.")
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
                raise Ended(f"the result is over {MAX_DOWNLOAD_BYTES >> 20} MB, so it was not saved")
            ext = MIME_EXT.get(mime) or Path(urllib.parse.urlparse(url).path).suffix.lstrip(".").lower()
            if ext == "jpeg":
                ext = "jpg"
            if ext not in ("png", "jpg", "webp", "mp4"):
                ext = "mp4" if kind == "video" else "png"
            dest = dest_stem.with_suffix("." + ext)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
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

def read_prompts(out_dir: Path, generator: str) -> dict[str, dict]:
    """The newest prompt per shot for one generator: {shot_id: {round, file, body, params}}."""
    found: dict[str, dict] = {}
    for round_no, directory in round_dirs(out_dir, "prompts"):
        for name in (f"{generator}.txt", f"revised-{generator}.txt"):
            path = directory / name
            if not path.is_file():
                continue
            current = None
            for raw in path.read_text(encoding="utf-8").splitlines():
                header = SHOT_HEADER.match(raw)
                if header:
                    current = {"round": round_no, "file": str(path.relative_to(out_dir)), "body": [], "params": {}, "refs": False}
                    found[header.group(1).lower()] = current
                    continue
                if current is None:
                    continue
                if raw.lstrip().startswith("#"):
                    text = raw.lstrip().lstrip("#").strip()
                    if text.lower().startswith("params"):
                        current["params"] = parse_params(text.split(":", 1)[-1])
                    elif text.lower().startswith("refs") and text.split(":", 1)[-1].strip():
                        current["refs"] = True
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
    exts = IMAGE_EXTS if kind == "frames" else ("mp4", "mov", "m4v", "webm")
    for ext in exts:
        path = out_dir / kind / f"round-{round_no}" / f"{shot_id}.{ext}"
        if path.exists():
            return path
    return None


def newest_frame(out_dir: Path, shot_id: str) -> Path | None:
    """The frame a clip starts from. It is uploaded, so a file that is a link out of the
    run folder is not this run's frame and is never returned."""
    for round_no, _ in reversed(round_dirs(out_dir, "frames")):
        path = existing(out_dir, "frames", round_no, shot_id)
        if path:
            return path if inside(out_dir, path) else None
    return None


def bridge_frame(out_dir: Path, shot_id: str, last: bool) -> Path | None:
    """The frame a bridge starts or ends on: a clip's last frame if one was kept, else the shot's frame."""
    if not SHOT_ID_RE.match(shot_id):
        return None
    kept = out_dir / "media" / "ends" / f"{shot_id}.jpg"
    if last and kept.exists() and inside(out_dir, kept):
        return kept
    return newest_frame(out_dir, shot_id)


def load_models() -> dict:
    data, err = load_json(MODELS_FILE)
    if err or not isinstance(data, dict):
        return {}
    return {k: v for k, v in (data.get("models") or {}).items() if isinstance(v, str)}


def plan(out_dir: Path, model: str, prompts_from: str | None, only: set[str] | None,
         replace: bool, sound: bool = False) -> dict:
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
    prompts = read_prompts(out_dir, generator)
    if not prompts:
        raise Stop(f"no prompts for '{generator}' in {out_dir}/prompts. Ask Claude: write {generator} prompts.")

    schema = model_schema(endpoint)
    video = is_video(schema)
    kind = "clips" if video else "frames"
    aspect = (shots_doc.get("project") or {}).get("aspect") or "16:9"
    audio = (shots_doc.get("project") or {}).get("audio")
    sound = sound or (isinstance(audio, dict) and audio.get("clips_have_sound") is True)
    jobs, skipped = [], []
    for shot in shots_doc.get("shots") or []:
        shot_id = shot.get("id")
        if not isinstance(shot_id, str) or not SHOT_ID_RE.match(shot_id):
            continue
        if only and shot_id not in only:
            continue
        entry = prompts.get(shot_id)
        if entry is None:
            skipped.append((shot_id, f"no {generator} prompt"))
            continue
        round_no = entry["round"]
        have = existing(out_dir, kind, round_no, shot_id)
        reviewed = (out_dir / "critiques" / f"round-{round_no}" / f"{shot_id}.critique.json").exists()
        if have and not video and reviewed:
            skipped.append((shot_id, f"round {round_no} frame is reviewed and stays as it is"))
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
        if not video and entry.get("refs"):
            # The prompt was written to go with pictures. Sent alone it is paid for and wrong.
            skipped.append((shot_id, "its prompt lists pictures under '# refs:', and this tool "
                                     "cannot send reference pictures yet. Make it in the generator's own app"))
            continue
        if video and source.get("type") == "generate" and source.get("start") and source.get("end"):
            # A bridge: it starts where one shot ends and ends where the next begins.
            frame = bridge_frame(out_dir, str(source["start"]), last=True) or frame
            end_frame = bridge_frame(out_dir, str(source["end"]), last=False)
            if end_frame is not None and not any(k in schema["properties"] for k in END_IMAGE_KEYS):
                skipped.append((shot_id, f"{endpoint} takes no end frame, so it cannot bridge two shots. Use one that does."))
                continue
        if video and frame is None:
            skipped.append((shot_id, "no frame to start the clip from"))
            continue
        seconds = float(shot.get("end") or 0) - float(shot.get("start") or 0)
        jobs.append({
            "shot": shot_id, "round": round_no, "prompt_file": entry["file"],
            "prompt": entry["body"], "params": entry["params"], "frame": frame,
            "end_frame": end_frame, "seconds": seconds,
            "dest": out_dir / kind / f"round-{round_no}" / shot_id,
            "input": build_input(schema, entry["body"], aspect, entry["params"], frame, seconds, end_frame, sound),
        })
    return {"endpoint": endpoint, "generator": generator, "video": video, "kind": kind,
            "aspect": aspect, "jobs": jobs, "skipped": skipped}


def describe(job: dict) -> str:
    shown = {k: v for k, v in job["input"].items() if k != "prompt" and not str(v).startswith("data:")}
    if job["frame"] is not None:
        shown["from"] = job["frame"].name
    if job.get("end_frame") is not None:
        shown["to"] = job["end_frame"].name
    return ", ".join(f"{k}={v}" for k, v in shown.items())


def pending_requests(log_path: Path) -> dict[tuple, dict]:
    """
    Requests that were sent and never saved, by (shot, round, model, prompt hash).

    A request is pending when its last line in generations.jsonl is `submitted`, or a
    `failed` line that says the request may still finish. Sending it again would be
    billed a second time, so the next run asks fal for it by its id.
    """
    pending: dict[tuple, dict] = {}
    tries: dict[tuple, int] = {}
    if not log_path.is_file():
        return pending
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        slot = (entry.get("shot"), entry.get("round"), entry.get("model"), entry.get("input_sha256"))
        event = entry.get("event")
        if event == "submitted" and entry.get("request_id") and entry.get("input_sha256"):
            pending[slot] = entry
            tries[slot] = 0
        elif event == "failed" and entry.get("resumable") and slot in pending:
            # Still open. After PICKUP_TRIES runs that could not bring it back, it is let
            # go, so a shot can never be stuck behind a request that will not return.
            tries[slot] += 1
            if tries[slot] >= PICKUP_TRIES:
                pending.pop(slot, None)
        elif event in ("saved", "failed"):
            pending.pop(slot, None)
    return pending


def execute(out_dir: Path, the_plan: dict, key: str, workers: int) -> int:
    log_path = out_dir / "generations.jsonl"
    lock = threading.Lock()
    pending = pending_requests(log_path)

    def log(entry: dict) -> None:
        with lock, log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")

    def one(job: dict) -> tuple[str, str | None]:
        base = {
            "shot": job["shot"], "round": job["round"], "model": the_plan["endpoint"],
            "prompt_file": job["prompt_file"],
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
            earlier = pending.get((base["shot"], base["round"], base["model"], base["input_sha256"]))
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
            log({**base, "at": iso_instant(), "event": "saved", "path": str(path.relative_to(out_dir)),
                 "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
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
            with lock:
                print(f"  FAIL  {job['shot']}: {err}")
            return (job["shot"], str(err))
        except Exception as err:  # one shot's surprise must not stop the others mid-flight
            log({**base, "at": iso_instant(), "event": "failed", "error": f"{type(err).__name__}: {err}",
                 **({"request_id": request["id"], "resumable": True} if request["id"] else {})})
            with lock:
                print(f"  FAIL  {job['shot']}: {type(err).__name__}: {err}")
            return (job["shot"], str(err))

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(one, the_plan["jobs"]))
    failed = [shot for shot, err in results if err]
    made = len(results) - len(failed)
    what = "clip" if the_plan["video"] else "frame"
    print(f"  {made} {what}{'' if made == 1 else 's'} saved" + (f", {len(failed)} failed" if failed else "") + ".")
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
                if video:
                    props.update({"start_image_url": {"type": "string"}, "tail_image_url": {"type": "string"},
                                  "duration": {"type": "string", "enum": ["3", "5", "10"]},
                                  "generate_audio": {"type": "boolean"}})
                else:
                    props.update({"image_size": {"anyOf": [{"enum": ["portrait_16_9", "landscape_16_9"]}]},
                                  "num_images": {"type": "integer"}, "seed": {"type": "integer"},
                                  "output_format": {"enum": ["jpeg", "png"]}})
                self.reply({"components": {"schemas": {"XInput": {"properties": props, "required": ["prompt"]}}}})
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
            checks.append(("logs the request id on submit and the hash on save",
                           sum(1 for e in log if e["event"] == "submitted" and e.get("request_id")) == 2
                           and sum(1 for e in log if e["event"] == "saved" and len(e.get("sha256", "")) == 64) == 2))
            checks.append(("the key is never written to the log", "test-key" not in (run / "generations.jsonl").read_text()))

            clips = plan(run, "test/video", "flux", {"shot_02"}, replace=False)
            sent = clips["jobs"][0]["input"]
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

            stuck, stuck_plan = clean_run("stuck")
            open_request(stuck, stuck_plan, "req-stuck", failures=PICKUP_TRIES)
            checks.append(("a request that three runs could not bring back is let go, so the shot is not stuck",
                           pending_requests(stuck / "generations.jsonl") == {}))
            open_request(stuck, stuck_plan, "req-stuck", failures=PICKUP_TRIES - 1)
            checks.append(("and one short of that it is still open", len(pending_requests(stuck / "generations.jsonl")) == 1))

            pinned_urls = queue_urls("test/image", "r 1/..", {"status_url": "https://evil.test/status",
                                                               "response_url": "https://evil.test/result"})
            kept_urls = queue_urls("test/image", "r1", {"status_url": f"{base}/a/status", "response_url": f"{base}/a"})
            checks.append(("the key only follows a status or result address on the queue's own host",
                           pinned_urls == (f"{base}/test/image/requests/r%201%2F../status", f"{base}/test/image/requests/r%201%2F..")
                           and kept_urls == (f"{base}/a/status", f"{base}/a")))

            moved = None
            try:
                http(base + "/moved", "test-key")
            except Unreachable as err:
                moved = str(err)
            checks.append(("a request that carries the key does not follow a redirect", moved is not None and landed["n"] == 0))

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
            except Ended as err:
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
            checks.append(("and it still counts as the shot's frame, so it is not made again over the file it points to",
                           not linked or (not relinked["jobs"] and "already has" in relinked["skipped"][0][1])))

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
        the_plan = plan(out_dir, args.model, args.prompts, only, args.replace, args.sound)

        what = "clip" if the_plan["video"] else "frame"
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
        key = find_key(out_dir.resolve())
        if not key:
            raise Stop("no fal key found. Set FAL_KEY, or put FAL_KEY=... in a .env file in this folder. "
                       "Get a key at https://fal.ai/dashboard/keys")
        print(f"\n  sending {count} request{'' if count == 1 else 's'} to fal")
        return execute(out_dir, the_plan, key, args.workers)
    except Stop as err:
        print(f"ERROR: {err}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
