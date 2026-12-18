#!/usr/bin/env python3
import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

BRAWLAPI = "https://api.brawlapi.com/v1"
GEAR_FILE = Path("assets/gear_notes.json")
PATCH_FILE = Path("assets/patch_notes.md")
PLACEHOLDER = "Pega acá las notas del próximo parche"
MAX_CHANGES = 20
REASON_MAX = 140
AIZA_REGEX = re.compile(r"AIza[0-9A-Za-z_\-]{35}")


def fetch_json(url: str, timeout: int = 30):
    req = Request(url, headers={"User-Agent": "BrawlDraft/4.1"})
    with urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_valid_names():
    data = fetch_json(BRAWLAPI + "/brawlers")
    arr = data if isinstance(data, list) else data.get("list", [])
    out = {}
    for b in arr:
        name = b.get("name")
        if not name:
            continue
        out[name] = {
            "gadgets": [g.get("name") for g in (b.get("gadgets") or []) if g.get("name")],
            "stars": [s.get("name") for s in (b.get("starPowers") or []) if s.get("name")],
        }
    return out


def check_no_leaked_key():
    for p in (PATCH_FILE, GEAR_FILE):
        if p.exists():
            if AIZA_REGEX.search(p.read_text(encoding="utf-8", errors="ignore")):
                print("ERROR: API key detectado en " + str(p) + ". Abortando.", file=sys.stderr)
                sys.exit(1)


def build_prompt(current: dict, valid: dict, patch_notes: str) -> str:
    output_example = {
        "changes": [
            {
                "brawler": "Griff",
                "by_map_type": {
                    "closed": {"gadget": "Wall Breaker", "star": "Reload"},
                    "open": {"gadget": "Keep the Change", "star": "Reload"},
                },
                "reason": "Brief explanation",
            }
        ]
    }
    parts = [
        "You are a Brawl Stars competitive analyst maintaining the gear database of a draft-assistant app.",
        "",
        "## Current gear_notes.json",
        "```json",
        json.dumps(current, ensure_ascii=False, indent=2),
        "```",
        "",
        "## Valid gear names per brawler (from BrawlAPI) — MUST match EXACTLY, case-sensitive",
        "```json",
        json.dumps(valid, ensure_ascii=False, indent=2),
        "```",
        "",
        "## Patch notes",
        patch_notes.strip(),
        "",
        "## Task",
        "For brawlers AFFECTED by the patch, decide if their optimal gadget or star power changed for either map type (\"closed\" or \"open\"). Output ONLY brawlers that need to be CREATED or UPDATED. Do NOT include brawlers whose recommendation stays the same.",
        "",
        "## Map types",
        "- \"closed\": many walls/bushes (Brawl Ball, Heist, some Gem Grab)",
        "- \"open\": few walls/bushes, long sightlines (Bounty, Knockout, open Gem Grab)",
        "",
        "## Rules",
        "1. Gadget and star names MUST be copied EXACTLY from the valid list. Never invent or translate.",
        "2. Include only the map types whose optimal gear changes.",
        "3. Only include a brawler if the patch clearly justifies the change. If unsure, skip.",
        "4. You MAY add a brawler not yet in gear_notes.json if the patch affects them.",
        f"5. Maximum {MAX_CHANGES} changes total.",
        f"6. `reason` must be at most {REASON_MAX} chars, referencing the patch change.",
        "",
        "## Output (JSON only, no markdown fences)",
        json.dumps(output_example, ensure_ascii=False, indent=2),
        "If nothing changes, return: {\"changes\": []}",
    ]
    return "\n".join(parts)


def call_gemini(prompt: str) -> str:
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.15,
            "maxOutputTokens": 8192,
        },
    }
    req = Request(
        f"{GEMINI_URL}?key={GEMINI_API_KEY}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=90) as r:
            data = json.loads(r.read().decode("utf-8"))
    except HTTPError as e:
        raise RuntimeError(f"Gemini HTTP {e.code}")
    except URLError as e:
        raise RuntimeError(f"Gemini network error: {e.reason}")
    cand = (data.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise RuntimeError(f"Gemini empty. finishReason={cand.get('finishReason')}")
    return text


def validate(changes, valid):
    if not isinstance(changes, list):
        raise ValueError("changes is not a list")
    if len(changes) > MAX_CHANGES:
        raise ValueError(f"too many changes: {len(changes)}")
    for i, ch in enumerate(changes):
        if not isinstance(ch, dict):
            raise ValueError(f"change[{i}] not an object")
        br = ch.get("brawler")
        if br not in valid:
            raise ValueError(f"change[{i}] unknown brawler: {br!r}")
        bmt = ch.get("by_map_type")
        if not isinstance(bmt, dict) or not bmt:
            raise ValueError(f"change[{i}] missing/empty by_map_type")
        for mt, entry in bmt.items():
            if mt not in ("closed", "open"):
                raise ValueError(f"change[{i}] unknown map_type {mt!r}")
            if entry is None:
                continue
            if not isinstance(entry, dict):
                raise ValueError(f"change[{i}].{mt} not object")
            g, s = entry.get("gadget"), entry.get("star")
            if g is None and s is None:
                raise ValueError(f"change[{i}].{mt} has neither gadget nor star")
            if g is not None and g not in valid[br]["gadgets"]:
                raise ValueError(f"change[{i}] invalid gadget {g!r} for {br}")
            if s is not None and s not in valid[br]["stars"]:
                raise ValueError(f"change[{i}] invalid star {s!r} for {br}")
        r = ch.get("reason")
        if not r or not isinstance(r, str):
            raise ValueError(f"change[{i}] missing reason")
        if len(r) > REASON_MAX:
            raise ValueError(f"change[{i}] reason too long ({len(r)})")
    return True


def apply_changes(current: dict, changes: list) -> dict:
    result = json.loads(json.dumps(current))
    for ch in changes:
        br = ch["brawler"]
        entry = result.get(br, {})
        merged = dict(entry.get("by_map_type", {}))
        for mt, data in ch["by_map_type"].items():
            if data is not None:
                merged[mt] = data
        entry["by_map_type"] = merged
        result[br] = entry
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--patch-file", default=str(PATCH_FILE))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not GEMINI_API_KEY:
        print("ERROR: GEMINI_API_KEY not set", file=sys.stderr)
        sys.exit(1)

    check_no_leaked_key()

    patch_path = Path(args.patch_file)
    if not patch_path.exists():
        print(f"ERROR: patch file not found: {patch_path}", file=sys.stderr)
        sys.exit(1)
    patch_notes = patch_path.read_text(encoding="utf-8")

    if PLACEHOLDER in patch_notes and len(patch_notes.strip()) < 200:
        print("Patch notes es placeholder/vacío. Nada que hacer.")
        sys.exit(0)
    if len(patch_notes.strip()) < 50:
        print("Patch notes demasiado corto. Nada que hacer.")
        sys.exit(0)

    current = json.loads(GEAR_FILE.read_text(encoding="utf-8")) if GEAR_FILE.exists() else {}
    valid = fetch_valid_names()
    print(f"Loaded {len(valid)} brawlers, {len(current)} entries")

    prompt = build_prompt(current, valid, patch_notes)
    print(f"Calling Gemini ({GEMINI_MODEL}), prompt={len(prompt)} chars")
    try:
        raw = call_gemini(prompt)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"ERROR: non-JSON: {e}", file=sys.stderr)
        print(raw[:600], file=sys.stderr)
        sys.exit(1)

    changes = parsed.get("changes", [])
    print(f"Gemini returned {len(changes)} change(s)")
    if not changes:
        print("No changes proposed.")
        sys.exit(0)

    try:
        validate(changes, valid)
    except ValueError as e:
        print(f"ERROR: validation failed: {e}", file=sys.stderr)
        print(json.dumps(parsed, ensure_ascii=False, indent=2)[:2000], file=sys.stderr)
        sys.exit(2)

    updated = apply_changes(current, changes)
    print(f"Validated {len(changes)} change(s):")
    for ch in changes:
        print(f"  · {ch['brawler']:16s} — {ch['reason'][:90]}")

    if args.dry_run:
        print("(dry-run) no file written")
        sys.exit(0)

    GEAR_FILE.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {GEAR_FILE}")


if __name__ == "__main__":
    main() 