#!/usr/bin/env python3
"""
Validate the provenance chain of a shotkit output tree.

This is the tool that answers "does this verdict still describe the file it reviewed."
Paths lie: a filename says nothing about the bytes behind it, so a frame regenerated
after its critique leaves every path reference intact and every claim about it wrong.
Content hashes are what make that detectable, and this walks them.

Checks:
  1. run.json validates against run.schema.json, and its run_id agrees with created_at.
  2. Rounds are numbered from 1 with no gaps and no duplicates.
  3. Every input hash in run.json still matches the file on disk. A brand-lock edited
     mid-project fails here instead of silently repointing the project's history.
  4. Every prompt hash recorded in run.json still matches the file on disk.
  5. Every critique validates against the schema and the gating invariant.
  6. Every critique's run_id matches run.json.
  7. Every critique's image, prompt, and brand-lock hashes match the files on disk.
  8. No two critiques cover the same shot in the same round. Two operators writing the
     same verdict path is a real conflict, not a silent overwrite.
  9. Every frame on disk has a critique for its round. An unreviewed frame is the
     failure mode where a re-roll slips past the gate on a stale ACCEPT.
     A round holds one picture per shot: two files under one shot id is an error, since
     the tools could show one and check the other. A clip has no review yet, so a clip on
     disk is a warning: nothing here says anyone looked at it.
 10. Every shot has at least one critique, and the latest verdict per shot is reported.
 11. Shots recorded as post_only still owe compositing work.
 12. Long form. A shot in a scene that ends on ACCEPT was compared with the picture of
     every lock it names and with its scene's master, and those pictures have not
     changed since. A lock picture remade after the verdict makes the verdict stale.

Exit status is 0 when the chain is intact. Add --require-accept to also demand that
every shot in shots.json has been reviewed and that its latest verdict is ACCEPT. That
is the pipeline stop condition made executable rather than described. A shot with no
critique at all is outstanding under --require-accept, so a tree nobody has reviewed
cannot pass the gate.

Usage:
    python tools/validate_provenance.py <output-dir> [...]
    python tools/validate_provenance.py <output-dir> --require-accept
    python tools/validate_provenance.py <output-dir> --json
    python tools/validate_provenance.py --examples
    python tools/validate_provenance.py --selftest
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
    IMAGE_EXTS,
    REPO_ROOT,
    critique_paths,
    find_frame,
    load_json,
    lock_picture,
    other_clips,
    round_dirs,
    run_id_timestamp,
    sha256_file,
    twin_pictures,
)
from validate_critique import _load_schema as _load_critique_schema
from validate_critique import validate_doc as validate_critique_doc

RUN_SCHEMA = (
    REPO_ROOT / "skills" / "storyboard-architect" / "templates" / "run.schema.json"
)
WORKED_RUN = REPO_ROOT / "skills" / "visual-asset-critic" / "examples" / "worked-run"


class Report:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.errors: list[str] = []
        self.warnings: list[str] = []
        # True when a reviewed frame may be absent, as in an example that ships web-size
        # copies in place of the files the critic hashed. A frame that is present and
        # does not match its hash is an error either way.
        self.frames_optional = False
        # One line per approval a person recorded with approve.py.
        self.approvals: list[str] = []
        self.shots: dict[str, dict] = {}
        # Every shot id in shots.json, in file order. Empty when shots.json is unreadable.
        self.shot_ids: list[str] = []
        self.rounds_seen: list[int] = []
        # (path, recorded, actual) -> the labels that referenced it. One edited file is
        # one problem, even when twenty critiques all hash it.
        self.hash_failures: dict[tuple[str, str, str], list[str]] = {}
        # shots.json as read, and per (shot, round) what the critique compared the frame with
        self.shots_doc: dict | None = None
        self.compared: dict[tuple[str, int], list[dict]] = {}
        # (shot id, round) -> the picture that check looked at, and its hash
        self.reviewed: dict[tuple[str, int], tuple[str | None, str | None]] = {}

    def as_dict(self) -> dict:
        return {
            "output_dir": str(self.output_dir),
            "ok": not self.errors,
            "errors": self.errors,
            "warnings": self.warnings,
            "rounds": self.rounds_seen,
            "shots": self.shots,
            "shot_ids": self.shot_ids,
            "unreviewed": unreviewed(self),
            "approvals": self.approvals,
        }


def _check_hash(
    report: Report, label: str, rel: str | None, expected: str | None,
    optional: bool = False,
) -> None:
    """Compare a recorded hash against the file currently on disk."""
    if not rel or not expected:
        return
    path = report.output_dir / rel
    if not path.exists():
        if optional:
            report.warnings.append(
                f"{label}: the reviewed file '{rel}' is not in this folder, so its hash was not checked"
            )
            return
        report.errors.append(f"{label}: '{rel}' is referenced but missing on disk")
        return
    actual = sha256_file(path)
    if actual == expected:
        return
    report.hash_failures.setdefault((rel, expected, actual), []).append(label)


def _finalize_hash_failures(report: Report) -> None:
    """Turn collected hash mismatches into one error per distinct mismatch."""
    for (rel, expected, actual), labels in report.hash_failures.items():
        # Print both hashes in full. Truncating them meant a single mistyped character
        # at the end produced a message showing two identical-looking strings and
        # asserting they differed, which is the least useful moment to be imprecise: a
        # hand-authored run.json is exactly where typos come from.
        detail = (
            f"'{rel}' does not match the hash recorded for it\n"
            f"          recorded: {expected}\n"
            f"          on disk:  {actual}"
        )
        if len(expected) != 64:
            detail += (
                f"\n          the recorded value is {len(expected)} characters, not 64, "
                f"so it is malformed rather than stale"
            )
        elif sum(a != b for a, b in zip(expected, actual)) <= 2:
            detail += (
                "\n          they differ in one or two characters, which usually means "
                "a typo in the recorded hash rather than a changed file"
            )
        if len(labels) == 1:
            detail += f"\n          referenced by: {labels[0]}"
        else:
            shown = ", ".join(labels[:3])
            more = f", and {len(labels) - 3} more" if len(labels) > 3 else ""
            detail += (
                f"\n          referenced by {len(labels)} places: {shown}{more}"
            )
        report.errors.append(detail)


def check_run_doc(report: Report) -> dict | None:
    run_path = report.output_dir / "run.json"
    if not run_path.exists():
        report.errors.append(
            "run.json is missing, so nothing pins this output to its inputs. A tree "
            "written before 3.0.0 has no provenance to check: write a run.json "
            "(schema at skills/storyboard-architect/templates/run.schema.json) or "
            "re-run storyboard-architect. This is reported as an error rather than a "
            "warning so a pipeline gate cannot pass an unauditable tree"
        )
        return None

    run_doc, err = load_json(run_path)
    if err:
        report.errors.append(f"run.json: {err}")
        return None

    schema, s_err = load_json(RUN_SCHEMA)
    if s_err:
        report.errors.append(f"run.schema.json: {s_err}")
        return None

    validator = Draft202012Validator(schema)
    for e in sorted(validator.iter_errors(run_doc), key=lambda x: list(x.path)):
        loc = "/".join(str(p) for p in e.path) or "(root)"
        report.errors.append(f"run.json schema: {loc}: {e.message}")
    if report.errors:
        return None

    stamp = run_id_timestamp(run_doc["run_id"])
    expected = run_doc["created_at"].replace("-", "").replace(":", "")
    if stamp != expected:
        report.errors.append(
            f"run.json: run_id timestamp '{stamp}' disagrees with "
            f"created_at '{run_doc['created_at']}'"
        )

    if run_doc["inputs"].get("brand_lock_configured") is False:
        report.warnings.append(
            "run.json: brand_lock_configured is false, so this run was built against "
            "an unfilled template rather than a real brand-lock"
        )

    inputs = run_doc["inputs"]
    _check_hash(report, "inputs", inputs.get("shots_ref"), inputs.get("shots_sha256"))
    _check_hash(
        report,
        "inputs",
        inputs.get("text_overlays_ref"),
        inputs.get("text_overlays_sha256"),
    )
    _check_hash(
        report, "inputs", inputs.get("brand_lock_ref"), inputs.get("brand_lock_sha256")
    )

    numbers = [r["round"] for r in run_doc.get("rounds", [])]
    report.rounds_seen = sorted(numbers)
    if len(numbers) != len(set(numbers)):
        report.errors.append("run.json: duplicate round numbers")
    if numbers and sorted(numbers) != list(range(1, max(numbers) + 1)):
        report.errors.append(
            f"run.json: rounds must run 1..N with no gaps, got {sorted(numbers)}"
        )

    for rnd in run_doc.get("rounds", []):
        for prompt in rnd.get("prompts", []):
            _check_hash(
                report,
                f"round {rnd['round']} prompt",
                prompt.get("ref"),
                prompt.get("sha256"),
            )
        for shot_id in rnd.get("post_only_shots", []) or []:
            report.warnings.append(
                f"round {rnd['round']}: {shot_id} is recorded as post-only, so it owes "
                f"compositing work that no prompt or frame will show"
            )

    return run_doc


def _round_of(path: Path, output_dir: Path, data: dict) -> int:
    """
    Which round a critique belongs to.

    The directory name wins, because that is the addressing scheme. A legacy critique
    sitting at the output root has no directory to read, so fall back to its own
    `round` field and then to 1.
    """
    try:
        parent = path.relative_to(output_dir).parent.name
    except ValueError:
        parent = ""
    if parent.startswith("round-") and parent[len("round-"):].isdigit():
        return int(parent[len("round-"):])
    declared = data.get("round")
    return declared if isinstance(declared, int) and declared >= 1 else 1


def check_critiques(report: Report, run_doc: dict | None) -> None:
    critique_validator = Draft202012Validator(_load_critique_schema())
    seen: dict[tuple[str, int], Path] = {}

    # critique_paths() is the one definition of "where critiques live", shared with
    # validate_critique.py and shots-to-html.py. Walking the round directories directly
    # meant this tool ignored a legacy root critique.json that the other two read, so
    # the preview showed a verdict badge for a shot this tool called unreviewed.
    for path in critique_paths(report.output_dir):
        try:
            rel = path.relative_to(report.output_dir)
        except ValueError:
            rel = path
        data, err = load_json(path)
        if err:
            report.errors.append(f"{rel}: {err}")
            continue
        if not isinstance(data, dict):
            report.errors.append(f"{rel}: top level is not an object")
            continue

        errors, warnings = validate_critique_doc(data, critique_validator)
        report.errors.extend(f"{rel}: {e}" for e in errors)
        report.warnings.extend(f"{rel}: {w}" for w in warnings)
        if errors:
            continue

        round_no = _round_of(path, report.output_dir, data)
        in_round_dir = rel.parent.name.startswith("round-")

        if in_round_dir and data.get("round") not in (None, round_no):
            report.errors.append(
                f"{rel}: declares round {data.get('round')} but sits in round-{round_no}/"
            )
        if run_doc and data.get("run_id") not in (None, run_doc["run_id"]):
            report.errors.append(
                f"{rel}: run_id '{data.get('run_id')}' does not match run.json "
                f"'{run_doc['run_id']}'"
            )

        shot_id = data.get("shot_id")
        if shot_id:
            key = (shot_id, round_no)
            if key in seen:
                report.errors.append(
                    f"{rel}: a second critique for {shot_id} in round {round_no} "
                    f"already exists at {seen[key]}; "
                    f"two operators reviewed the same shot in the same round"
                )
            else:
                seen[key] = rel

        _check_hash(report, f"{rel} image", data.get("image_ref"), data.get("image_sha256"),
                    optional=report.frames_optional)
        _check_hash(report, f"{rel} prompt", data.get("prompt_ref"), data.get("prompt_sha256"))
        _check_hash(
            report,
            f"{rel} brand-lock",
            data.get("brand_lock_ref"),
            data.get("brand_lock_sha256"),
        )

        if shot_id:
            report.compared[(shot_id, round_no)] = data.get("compared_to") or []
            report.reviewed[(shot_id, round_no)] = (data.get("image_ref"), data.get("image_sha256"))
            entry = report.shots.setdefault(shot_id, {"rounds": {}})
            entry["rounds"][str(round_no)] = {
                "verdict": data.get("verdict"),
                "confidence": data.get("confidence"),
                "critique_ref": str(rel),
                "issues": len(data.get("issues", [])),
            }


def check_coverage(report: Report, run_doc: dict | None) -> None:
    shots_rel = "shots.json"
    if run_doc:
        shots_rel = run_doc["inputs"].get("shots_ref", "shots.json")
    shots_data, err = load_json(report.output_dir / shots_rel)
    shot_ids: list[str] = []
    if err:
        report.warnings.append(f"coverage: cannot read {shots_rel}, skipped ({err})")
    elif isinstance(shots_data, dict):
        shot_ids = [
            s["id"] for s in shots_data.get("shots", []) if isinstance(s.get("id"), str)
        ]
    report.shot_ids = shot_ids
    report.shots_doc = shots_data if isinstance(shots_data, dict) else None

    reviewed_by_round: dict[int, set[str]] = {}
    for shot_id, entry in report.shots.items():
        for rnd in entry["rounds"]:
            reviewed_by_round.setdefault(int(rnd), set()).add(shot_id)

    for round_no, directory in round_dirs(report.output_dir, "frames"):
        reviewed = reviewed_by_round.get(round_no, set())
        for path in sorted(directory.iterdir()):
            if path.suffix.lstrip(".").lower() not in IMAGE_EXTS:
                continue
            frame_shot = path.stem
            if frame_shot not in reviewed:
                report.errors.append(
                    f"coverage: frames/round-{round_no}/{path.name} has no critique for "
                    f"round {round_no}; it was never reviewed"
                )

    for round_no, shot, names in twin_pictures(report.output_dir):
        report.errors.append(
            f"coverage: round {round_no} of {shot} has {' and '.join(names)}. A round has one "
            f"picture per shot; keep the one that was checked"
        )

    from approve import clips_in_use, status as approval_status  # here, because approve.py reads this module

    signed = any(a["holds"] and a["what"] == "delivery" for a in approval_status(report.output_dir)[0])
    clips = sorted(clips_in_use(report.output_dir))
    if clips and not signed:
        report.warnings.append(
            f"coverage: the clips of {', '.join(clips)} are not covered by any check or approval. "
            f"Watch them, then: sk approve <folder> --by \"Name\" --what delivery"
        )
    unused = [path for group in other_clips(report.output_dir, list(shot_ids)) for path in group]
    if unused:
        report.warnings.append(
            f"coverage: no shot uses {', '.join(unused[:5])}" + (f" and {len(unused) - 5} more" if len(unused) > 5 else "")
            + ". A shot uses the newest clip named for it: clips/round-N/<shot id>.mp4"
        )

    for shot_id in shot_ids:
        entry = report.shots.get(shot_id)
        if not entry:
            report.warnings.append(
                f"coverage: {shot_id} has no critique in any round"
            )
            continue
        latest = max(int(r) for r in entry["rounds"])
        entry["latest_round"] = latest
        entry["latest_verdict"] = entry["rounds"][str(latest)]["verdict"]

        # The picture in use has to be the picture that check looked at. When the reviewed
        # file is gone, or is this one with new bytes, its hash check has said so already.
        ref, digest = report.reviewed.get((shot_id, latest), (None, None))
        in_use = find_frame(report.output_dir, shot_id)
        named = in_use.parent.name[len("round-"):] if in_use and in_use.parent.name.startswith("round-") else ""
        if named and str(int(named)) not in entry["rounds"]:
            continue  # a round with no check at all, which is an error above
        reviewed = report.output_dir / ref if isinstance(ref, str) else None
        if digest and in_use and reviewed and reviewed.is_file() and not in_use.samefile(reviewed) \
                and sha256_file(in_use) != digest:
            report.errors.append(
                f"coverage: the round {latest} check of {shot_id} looked at {ref}, and the picture "
                f"in use is {in_use.relative_to(report.output_dir)}; that one was never reviewed"
            )

    for shot_id in report.shots:
        if shot_ids and shot_id not in shot_ids:
            report.errors.append(
                f"coverage: a critique names {shot_id}, which is not in {shots_rel}"
            )


def check_continuity(report: Report) -> None:
    """
    Long form: a frame is accepted against its locks, and the locks have not moved since.

    Only the latest verdict of each shot is held to this. An earlier round is history. A
    finding is an error under ACCEPT and a warning otherwise, because a frame that is
    being made again will be compared again.
    """
    doc = report.shots_doc
    if not doc or not doc.get("scenes"):
        return
    out = report.output_dir
    locks = {lk["id"]: lk for lk in doc.get("locks") or [] if isinstance(lk, dict) and lk.get("id")}
    shots = {sh["id"]: sh for sh in doc.get("shots") or [] if isinstance(sh.get("id"), str)}

    for shot_id, entry in report.shots.items():
        shot = shots.get(shot_id)
        latest = entry.get("latest_round")
        if not shot or not shot.get("scene") or latest is None:
            continue
        accepted = entry.get("latest_verdict") == "ACCEPT"
        sink = report.errors if accepted else report.warnings
        compared = report.compared.get((shot_id, latest), [])
        listed = {(c["kind"], c["id"]) for c in compared}

        owed = [
            lid for lid in shot.get("locks") or []
            if lid in locks and locks[lid].get("kind") != "look"
            and lock_picture(out, locks[lid]) and ("lock", lid) not in listed
        ]
        master = shot.get("derives_from")
        if master and find_frame(out, master) and ("master", master) not in listed:
            owed.append(f"its master {master}")
        if owed:
            sink.append(
                f"continuity: {shot_id} is {entry.get('latest_verdict')} in round {latest} and "
                f"was not compared with {', '.join(owed)}. A frame can be a good picture "
                f"and still be a different person; list each under compared_to"
            )

        for item in compared:
            known = locks if item["kind"] == "lock" else shots
            if item["id"] not in known:
                report.errors.append(
                    f"continuity: the round {latest} critique of {shot_id} compares it with "
                    f"{item['id']}, which is not in shots.json"
                )
                continue
            path = out / item["image_ref"]
            if not path.is_file() or out.resolve() not in path.resolve().parents:
                # with --frames-optional a missing picture is not a failure, and it is still said
                (report.warnings if report.frames_optional else sink).append(
                    f"continuity: {shot_id} was compared with '{item['image_ref']}', "
                    f"which is not in this folder"
                    + (", so the comparison is not checked" if report.frames_optional else "")
                )
                continue
            # The picture has to be the one that stands now. A superseded lock picture or
            # an old round of the master never changes on disk, so its hash proves nothing.
            current = None
            if item["kind"] == "lock":
                current = lock_picture(out, locks[item["id"]])
            elif item["kind"] == "master":
                current = find_frame(out, item["id"])
            if current is not None and current.resolve() != path.resolve():
                sink.append(
                    f"continuity: {shot_id} was compared with '{item['image_ref']}', and the "
                    f"picture of {item['id']} is now '{current.relative_to(out)}'. "
                    + ("Its ACCEPT describes a picture that was replaced; review the frame again"
                       if accepted else "Compare it with the new picture in the next round")
                )
                continue
            if sha256_file(path) != item["image_sha256"]:
                sink.append(
                    f"continuity: {shot_id} was reviewed against '{item['image_ref']}', which "
                    f"has changed since. "
                    + ("Its ACCEPT describes a picture that is gone; review the frame again"
                       if accepted else "Compare it with the new picture in the next round")
                )


def check_approvals(report: Report) -> None:
    """A person's approval, from approve.py. Malformed is an error. One that no longer
    holds is a warning: the files are intact, but what was approved has changed since."""
    from approve import status  # here, because approve.py reads this module

    docs, errors = status(report.output_dir)
    report.errors.extend(errors)
    for doc in docs:
        line = f"{doc['what']} approved by {doc['by']} at {doc['at']}"
        report.approvals.append(line + ("" if doc["holds"] else f" (no longer holds: {doc['why']})"))
        if not doc["holds"]:
            report.warnings.append(f"{doc['_ref']}: this approval no longer holds: {doc['why']}")


def validate_tree(output_dir: Path, frames_optional: bool = False, with_approvals: bool = True) -> Report:
    report = Report(output_dir)
    report.frames_optional = frames_optional
    if not output_dir.is_dir():
        report.errors.append(f"not a directory: {output_dir}")
        return report
    run_doc = check_run_doc(report)
    check_critiques(report, run_doc)
    check_coverage(report, run_doc)
    check_continuity(report)
    _finalize_hash_failures(report)
    if with_approvals and (output_dir / "approvals").is_dir():
        check_approvals(report)
    return report


def unreviewed(report: Report) -> list[str]:
    """Shots in shots.json with no critique in any round."""
    return [s for s in report.shot_ids if s not in report.shots]


def outstanding(report: Report) -> list[str]:
    """
    Shots that stop --require-accept: never reviewed, or latest verdict not ACCEPT.

    A shot with no critique counts. Skipping it meant a tree with no critiques at all
    passed the gate before a single frame had been looked at.
    """
    open_shots = set(unreviewed(report))
    open_shots.update(
        shot_id
        for shot_id, entry in report.shots.items()
        if entry.get("latest_verdict") != "ACCEPT"
    )
    return sorted(open_shots)


def selftest() -> int:
    """Run the bundled worked example, then tamper with a copy and prove drift is caught."""
    import shutil
    import tempfile

    ok = True

    clean = validate_tree(WORKED_RUN)
    if clean.errors:
        print(f"  FAIL  selftest: the bundled worked run should be clean, got: {clean.errors}")
        ok = False
    else:
        print("  ok    selftest: the bundled worked run passes")

    if outstanding(clean):
        print(f"  FAIL  selftest: worked run should have no outstanding shots, got {outstanding(clean)}")
        ok = False
    else:
        print("  ok    selftest: every shot in the worked run ends on ACCEPT")

    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        frame = scratch / "frames" / "round-2" / "shot_02.png"
        frame.write_bytes(frame.read_bytes() + b"\x00")
        report = validate_tree(scratch)
        if any("does not match the hash recorded" in e for e in report.errors):
            print("  ok    selftest: a frame regenerated after its critique is caught")
        else:
            print(f"  FAIL  selftest: frame tampering was not caught, got: {report.errors}")
            ok = False

    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        lock = scratch / "brand-lock.snapshot.md"
        lock.write_text(lock.read_text() + "\n<!-- edited mid-project -->\n")
        report = validate_tree(scratch)
        if any("brand-lock.snapshot.md' does not match" in e for e in report.errors):
            print("  ok    selftest: a brand-lock edited mid-project is caught")
        else:
            print(f"  FAIL  selftest: brand-lock drift was not caught, got: {report.errors}")
            ok = False

    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        src = scratch / "critiques" / "round-2" / "shot_02.critique.json"
        (scratch / "critiques" / "round-2" / "shot_02.operator-b.json").write_text(
            src.read_text()
        )
        report = validate_tree(scratch)
        if any("two operators reviewed the same shot" in e for e in report.errors):
            print("  ok    selftest: two critiques for one shot in one round is caught")
        else:
            print(f"  FAIL  selftest: duplicate critique was not caught, got: {report.errors}")
            ok = False

    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        source = scratch / "frames" / "round-2" / "shot_02.png"
        (scratch / "frames" / "round-2" / "shot_01.png").write_bytes(source.read_bytes())
        report = validate_tree(scratch)
        if any("was never reviewed" in e for e in report.errors):
            print("  ok    selftest: a frame with no critique for its round is caught")
        else:
            print(f"  FAIL  selftest: unreviewed frame was not caught, got: {report.errors}")
            ok = False

    # brief_sources is optional. When it is there, every tag is one of the three.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        run_path = scratch / "run.json"
        run_doc = json.loads(run_path.read_text())
        run_doc["brief_sources"] = {"duration": "given", "aspect": "suggested", "brand_lock": "to_confirm"}
        run_path.write_text(json.dumps(run_doc))
        report = validate_tree(scratch)
        if not report.errors:
            print("  ok    selftest: a run.json with brief_sources passes")
        else:
            print(f"  FAIL  selftest: a valid brief_sources was rejected, got: {report.errors}")
            ok = False
        run_doc["brief_sources"]["aspect"] = "guessed"
        run_path.write_text(json.dumps(run_doc))
        report = validate_tree(scratch)
        if any("brief_sources/aspect" in e for e in report.errors):
            print("  ok    selftest: an unknown brief_sources tag is caught")
        else:
            print(f"  FAIL  selftest: a bad brief_sources tag was not caught, got: {report.errors}")
            ok = False

    # A legacy tree keeps its critique at the output root. validate_critique.py and
    # shots-to-html.py both read it, so this tool has to as well: reporting a shot as
    # unreviewed while the preview shows its verdict badge is the exact kind of
    # disagreement between consumers that this release exists to remove.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "legacy"
        scratch.mkdir()
        shutil.copy(WORKED_RUN / "shots.json", scratch / "shots.json")
        shutil.copy(
            WORKED_RUN / "critiques" / "round-1" / "shot_01.critique.json",
            scratch / "critique.json",
        )
        report = validate_tree(scratch)
        if "shot_01" in report.shots:
            print("  ok    selftest: a legacy root critique.json is still discovered")
        else:
            print(
                "  FAIL  selftest: legacy root critique.json was ignored; "
                f"shots seen: {sorted(report.shots)}"
            )
            ok = False

    # --require-accept on a tree nobody has reviewed. The chain is intact, since there is
    # nothing to contradict it, but every shot is still open.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        shutil.rmtree(scratch / "critiques")
        shutil.rmtree(scratch / "frames")
        report = validate_tree(scratch)
        expected = sorted(report.shot_ids)
        if not report.errors and expected and outstanding(report) == expected:
            print("  ok    selftest: an unreviewed tree fails --require-accept")
        else:
            print(
                "  FAIL  selftest: an unreviewed tree should leave every shot outstanding, "
                f"got outstanding={outstanding(report)} errors={report.errors}"
            )
            ok = False
        code = _exit_code([report], require_accept=True)
        if code != 0:
            print("  ok    selftest: --require-accept exits non-zero with no critiques")
        else:
            print("  FAIL  selftest: --require-accept exited 0 with no critiques")
            ok = False

    # One shot reviewed and accepted, the other never reviewed.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        shutil.rmtree(scratch / "critiques" / "round-2")
        shutil.rmtree(scratch / "frames" / "round-2")
        (scratch / "critiques" / "round-1" / "shot_02.critique.json").unlink()
        (scratch / "frames" / "round-1" / "shot_02.png").unlink()
        report = validate_tree(scratch)
        if "shot_02" in outstanding(report) and "shot_01" not in outstanding(report):
            print("  ok    selftest: a partly reviewed tree names only the unreviewed shot")
        else:
            print(f"  FAIL  selftest: expected only shot_02 outstanding, got {outstanding(report)}")
            ok = False

    # A reviewed frame that is not in the folder. By default that is an error. With
    # --frames-optional it is a warning, and a frame that is present but edited still fails.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        gone = scratch / "frames" / "round-1" / "shot_01.png"
        gone.unlink()
        strict = validate_tree(scratch)
        loose = validate_tree(scratch, frames_optional=True)
        if strict.errors and not loose.errors and any("not in this folder" in w for w in loose.warnings):
            print("  ok    selftest: a missing reviewed frame is an error, or a warning with --frames-optional")
        else:
            print(f"  FAIL  selftest: missing frame: strict={strict.errors} loose={loose.errors}")
            ok = False
        edited = scratch / "frames" / "round-1" / "shot_02.png"
        edited.write_bytes(edited.read_bytes() + b"x")
        if validate_tree(scratch, frames_optional=True).errors:
            print("  ok    selftest: --frames-optional still fails a frame that is present and edited")
        else:
            print("  FAIL  selftest: --frames-optional let an edited frame through")
            ok = False

    # Two pictures under one shot id in one round, and a clip nothing has checked.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        (scratch / "clips" / "round-1").mkdir(parents=True)
        (scratch / "clips" / "round-1" / "shot_01.mp4").write_bytes(b"clip")
        clip = validate_tree(scratch)
        (scratch / "clips/round-1/shot_02 final.mov").write_bytes(b"clip")
        stray = validate_tree(scratch)
        (scratch / "clips/round-1/shot_02 final.mov").unlink()
        shutil.copy(scratch / "frames/round-1/shot_01.png", scratch / "frames/round-2/shot_02.jpg")
        twin = validate_tree(scratch)
        (scratch / "frames/round-2/shot_02.jpg").unlink()
        (scratch / "frames/round-02").mkdir()
        shutil.copy(scratch / "frames/round-1/shot_01.png", scratch / "frames/round-02/shot_02.png")
        split = validate_tree(scratch)
        shutil.rmtree(scratch / "frames/round-02")
        review = scratch / "critiques/round-2/shot_02.critique.json"
        said = json.loads(review.read_text())
        said["image_ref"] = "frames/round-1/shot_02.png"
        said["image_sha256"] = sha256_file(scratch / said["image_ref"])
        review.write_text(json.dumps(said))
        shutil.copy(scratch / "frames/round-1/shot_01.png", scratch / "frames/round-2/shot_02.png")
        elsewhere = validate_tree(scratch)
        shutil.copy(WORKED_RUN / "frames/round-2/shot_02.png", scratch / "frames/round-2/shot_02.png")
        shutil.copy(WORKED_RUN / "critiques/round-2/shot_02.critique.json", review)
        (scratch / "critiques/round-3").mkdir()
        third = json.loads(review.read_text())
        third["round"] = 3
        (scratch / "critiques/round-3/shot_02.critique.json").write_text(json.dumps(third))
        (scratch / "generated").mkdir()
        shutil.copy(scratch / "frames/round-1/shot_01.png", scratch / "generated/shot_02.png")
        again = validate_tree(scratch)
        third["image_ref"], third["image_sha256"] = said["image_ref"], said["image_sha256"]
        (scratch / "critiques/round-3/shot_02.critique.json").write_text(json.dumps(third))
        later = validate_tree(scratch)
        for label, good in (
            ("a clip is named as not checked, and is not an error",
             not clip.errors and any("clips of shot_01" in w for w in clip.warnings)),
            ("a clip named for no shot is named, and is not an error",
             not stray.errors and any("no shot uses clips/round-1/shot_02 final.mov" in w for w in stray.warnings)),
            ("two pictures for one shot in one round is an error",
             any("shot_02.jpg and frames/round-2/shot_02.png" in e for e in twin.errors)),
            ("two folders for one round is an error", any("frames/round-02/shot_02.png" in e for e in split.errors)),
            ("a check that looked at another picture does not cover the one in use",
             any("never reviewed" in e for e in elsewhere.errors)),
            ("nor does a later check that names an old picture", any("never reviewed" in e for e in later.errors)),
            ("a picture checked again later is still checked, with an old generated/ copy about", not again.errors),
        ):
            print(f"  {'ok  ' if good else 'FAIL'}  selftest: {label}")
            ok = ok and good

    # Long form. Give the worked run a scene, a lock with a picture, and a master, and
    # prove an accepted frame has to have been compared with them.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "run"
        shutil.copytree(WORKED_RUN, scratch)
        plan = json.loads((scratch / "shots.json").read_text())
        plan["scenes"] = [{"id": "scene_01", "title": "The desk"}]
        plan["locks"] = [{"id": "lock_founder", "kind": "character", "name": "The founder",
                          "sentence": "A founder, mid-thirties, navy crewneck."}]
        plan["shots"][0].update(scene="scene_01", setup="master", locks=["lock_founder"])
        plan["shots"][1].update(scene="scene_01", setup="single", locks=["lock_founder"],
                                derives_from="shot_01")
        (scratch / "shots.json").write_text(json.dumps(plan, indent=2))
        run = json.loads((scratch / "run.json").read_text())
        run["inputs"]["shots_sha256"] = sha256_file(scratch / "shots.json")
        (scratch / "run.json").write_text(json.dumps(run, indent=2))
        (scratch / "locks").mkdir()
        lock_file = scratch / "locks" / "lock_founder.png"
        shutil.copy(scratch / "frames" / "round-1" / "shot_01.png", lock_file)

        report = validate_tree(scratch)
        if any("shot_02 is ACCEPT" in e and "lock_founder" in e and "its master shot_01" in e
               for e in report.errors):
            print("  ok    selftest: long form: an ACCEPT that was not compared with its lock and master is caught")
        else:
            print(f"  FAIL  selftest: an uncompared ACCEPT passed, got: {report.errors}")
            ok = False

        def compare(rel: str, items: list[dict]) -> None:
            path = scratch / rel
            doc = json.loads(path.read_text())
            doc["version"] = "1.2"
            doc["compared_to"] = items
            path.write_text(json.dumps(doc, indent=2))

        lock_item = {"kind": "lock", "id": "lock_founder", "image_ref": "locks/lock_founder.png",
                     "image_sha256": sha256_file(lock_file), "holds": True}
        master_item = {"kind": "master", "id": "shot_01", "image_ref": "frames/round-1/shot_01.png",
                       "image_sha256": sha256_file(scratch / "frames" / "round-1" / "shot_01.png"),
                       "holds": True}
        compare("critiques/round-1/shot_01.critique.json", [lock_item])
        compare("critiques/round-2/shot_02.critique.json", [lock_item, master_item])
        report = validate_tree(scratch)
        if not report.errors:
            print("  ok    selftest: long form: frames compared with their lock and master pass")
        else:
            print(f"  FAIL  selftest: a compared tree failed, got: {report.errors}")
            ok = False

        # The picture a frame was held against has to be the one that stands now.
        (scratch / "locks" / "superseded").mkdir()
        old_lock = scratch / "locks" / "superseded" / "lock_founder.png"
        shutil.copy(lock_file, old_lock)
        compare("critiques/round-2/shot_02.critique.json", [
            dict(lock_item, image_ref="locks/superseded/lock_founder.png"), master_item])
        report = validate_tree(scratch)
        if any("shot_02 was compared with 'locks/superseded/lock_founder.png'" in e for e in report.errors):
            print("  ok    selftest: long form: an ACCEPT held against a superseded lock picture is caught")
        else:
            print(f"  FAIL  selftest: a superseded lock picture passed, got: {report.errors}")
            ok = False
        compare("critiques/round-2/shot_02.critique.json", [lock_item, master_item])

        lock_file.write_bytes(lock_file.read_bytes() + b"\x00")
        report = validate_tree(scratch)
        if sum("locks/lock_founder.png', which has changed since" in e for e in report.errors) == 2:
            print("  ok    selftest: long form: a lock picture remade after the verdict makes each ACCEPT stale")
        else:
            print(f"  FAIL  selftest: a remade lock picture was not caught, got: {report.errors}")
            ok = False

        compare("critiques/round-2/shot_02.critique.json",
                [{**lock_item, "id": "lock_ghost"}, master_item])
        report = validate_tree(scratch)
        if any("lock_ghost, which is not in shots.json" in e for e in report.errors):
            print("  ok    selftest: long form: a comparison with a lock that is not in the plan is caught")
        else:
            print(f"  FAIL  selftest: an unknown lock in compared_to passed, got: {report.errors}")
            ok = False

    # The all-ACCEPT worked run passes the full gate.
    if _exit_code([clean], require_accept=True) == 0:
        print("  ok    selftest: an all-ACCEPT tree passes --require-accept")
    else:
        print("  FAIL  selftest: the all-ACCEPT worked run failed --require-accept")
        ok = False

    print()
    print("Selftest passed." if ok else "Selftest FAILED.")
    return 0 if ok else 1


def _exit_code(reports: list[Report], require_accept: bool) -> int:
    if any(r.errors for r in reports):
        return 1
    if require_accept and any(outstanding(r) for r in reports):
        return 1
    return 0


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("Usage: python tools/validate_provenance.py <output-dir> [...]")
        print("       python tools/validate_provenance.py <output-dir> --require-accept")
        print("       python tools/validate_provenance.py <output-dir> --frames-optional")
        print("       python tools/validate_provenance.py --examples")
        print("       python tools/validate_provenance.py --selftest")
        return 2
    if any(a in ("--selftest", "--examples") for a in args) and any(not a.startswith("-") for a in args):
        # Both ignore the folder, so a gate given one of them would pass without looking.
        print("ERROR: --selftest and --examples check this tool, not a folder. Leave one of them out")
        return 2
    if "--selftest" in args:
        return selftest()

    known = {"--require-accept", "--frames-optional", "--json", "--examples", "--selftest"}
    unknown = [a for a in args if a.startswith("-") and a not in known]
    if unknown:
        # A misspelled gate that is ignored is a gate that passes.
        print(f"ERROR: unknown option {unknown[0]}. Known: {', '.join(sorted(known))}")
        return 2

    require_accept = "--require-accept" in args
    as_json = "--json" in args
    targets_raw = [a for a in args if not a.startswith("--")]

    if "--examples" in args:
        targets = [WORKED_RUN]
    elif targets_raw:
        targets = [Path(t) for t in targets_raw]
    else:
        print("ERROR: no output directory given")
        return 2

    frames_optional = "--frames-optional" in args
    reports = [validate_tree(t, frames_optional) for t in targets]

    if as_json:
        print(json.dumps([r.as_dict() for r in reports], indent=2))
    else:
        print(f"Validating provenance for {len(reports)} output tree(s)")
        print()
        for report in reports:
            try:
                label = report.output_dir.relative_to(REPO_ROOT)
            except ValueError:
                label = report.output_dir
            if report.errors:
                print(f"  FAIL  {label}")
                for err in report.errors:
                    print(f"        - {err}")
            else:
                total = len(report.shot_ids) or len(report.shots)
                reviewed = len([s for s in report.shots if not report.shot_ids or s in report.shot_ids])
                print(
                    f"  ok    {label}  ({total} shot(s), {reviewed} reviewed, "
                    f"rounds {report.rounds_seen or 'none'})"
                )
            for warn in report.warnings:
                print(f"  warn  {label}: {warn}")
            listed = report.shot_ids or sorted(report.shots)
            extra = [s for s in sorted(report.shots) if s not in listed]
            for shot_id in list(listed) + extra:
                entry = report.shots.get(shot_id)
                if entry is None:
                    print(f"        {shot_id}: no critique")
                    continue
                verdict = entry.get("latest_verdict", "?")
                print(
                    f"        {shot_id}: {verdict} "
                    f"(round {entry.get('latest_round', '?')})"
                )
            for line in report.approvals:
                print(f"        {line}")
            if not report.approvals:
                print("        no approval by a person is recorded")
        print()

    failed = any(r.errors for r in reports)
    unresolved = {
        str(r.output_dir): outstanding(r) for r in reports if outstanding(r)
    }

    if not as_json:
        if failed:
            total = sum(len(r.errors) for r in reports)
            print(f"FAILED: {total} provenance error(s).")
        elif require_accept and unresolved:
            for r in reports:
                shots = outstanding(r)
                if not shots:
                    continue
                never = [s for s in shots if s in unreviewed(r)]
                other = [s for s in shots if s not in never]
                if never:
                    print(f"NOT DONE: {r.output_dir} has shots with no critique: {', '.join(never)}")
                if other:
                    print(f"NOT DONE: {r.output_dir} has shots not yet ACCEPT: {', '.join(other)}")
        else:
            print("Provenance chain intact.")

    return _exit_code(reports, require_accept)


if __name__ == "__main__":
    sys.exit(main())
