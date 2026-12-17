#!/usr/bin/env python3
"""
Actualiza assets/gear_notes.json a partir de assets/patch_notes.md usando Gemini.

Seguridad:
  - La API key SOLO viene de env GEMINI_API_KEY (cargada como Secret de GitHub Actions).
  - NUNCA se lee de archivos del repo, NUNCA se loguea, NUNCA se devuelve en errores.

Validaciones (si alguna falla, NO escribe nada y sale con código != 0):
  - Todo brawler devuelto por Gemini debe existir en BrawlAPI.
  - Cada gadget/star debe existir EXACTAMENTE en las listas de ESE brawler (case-sensitive).
  - Máximo 20 cambios por corrida.
  - Cada cambio debe traer al menos un gadget/star en algún map_type.
  - Cada cambio debe traer "reason" (≤ 140 chars).

Idempotente: correrlo dos veces con el mismo patch_notes no duplica cambios.

Exit codes:
  0  éxito (cambios aplicados, o nada que hacer)
  1  error de API / JSON inválido de Gemini / config faltante
  2  validación falló (no se escribió nada)
"""
import argparse
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL   = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
GEMINI_URL     = (
    f"https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

BRAWLAPI    = "https://api.brawlapi.com/v1"
GEAR_FILE   = Path("assets/gear_notes.json")
PATCH_FILE  = Path("assets/patch_notes.md")
PLACEHOLDER = "Pega acá las notas del próximo parche"
MAX_CHANGES = 20
REASON_MAX  = 140

# Patrón que detecta un API key de Gemini (para abortar si alguien lo pegó por error)
AIZA_REGEX = re.compile(r"AIza[0-9A-Za-z_\-]{35}")


def fetch_json(url: str, timeout: int = 30):
    req = Request(url, headers={"User-Agent": "BrawlDraft/4.1"})
    with urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_valid_names():
    """{brawler_name: {gadgets: [...], stars: [...]}} con nombres canónicos de BrawlAPI."""
    data = fetch_json(BRAWLAPI + "/brawlers")
    arr = data if isinstance(data, list) else data.get("list", [])
    out = {}
    for b in arr:
        name = b.get("name")
        if not name:
            continue
        out[name] = {
            "gadgets": [g.get("name") for g in (b.get("gadgets") or []) if g.get("name")],
            "stars":   [s.get("name") for s in (b.get("starPowers") or []) if s.get("name")],
        }
    return out


def check_no_leaked_key():
    """Aborta si un API key quedó pegado por accidente en los archivos que tocamos."""
    for p in (PATCH_FILE, GEAR_FILE):
        if p.exists():
            text = p.read_text(encoding="utf-8", errors="ignore")
            if AIZA_REGEX.search(text):
                print(f"ERROR: API key detectado en {p}. Abortando por seguridad.", file=sys.stderr)
                sys.exit(1)


def build_prompt(current: dict, valid: dict, patch_notes: str) -> str:
    return f"""You are a Brawl Stars competitive analyst maintaining the gear database of a draft-assistant app.

## Current gear_notes.json (curated gear picks per brawler, per map type)
```json
{json.dumps(current, ensure_ascii=False, indent=2)}