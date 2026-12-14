#!/usr/bin/env python3
"""
Genera docs/meta.json a partir de BrawlAPI (/maps y /brawlers) + assets/draft_knowledge.json.
Estructura de salida:
{
  "Brawl Ball": {"Spike": {"wr_global": 58.5}, ...},      <- una clave por modo
  "mapas": {"Mapa": {"modo": "Brawl Ball", "wr": {"Spike": 55.0}}},   <- WR por mapa
  "roles": {"Spike": "Daño"}, "synergies": {...}, "counters": {...},
  "_info": {"version": "...", "updated": "..."}
}
Las sinergias, counters y roles manuales salen de assets/draft_knowledge.json (la API no los trae).
"""
import json, os, sys, datetime, urllib.request

API = "https://api.brawlapi.com/v1"
ROLES = {"damage dealer": "Daño", "tank": "Tanque", "support": "Soporte", "marksman": "Francotirador",
         "artillery": "Artillero", "controller": "Controlador", "assassin": "Asesino"}

def get(path):
    req = urllib.request.Request(API + path, headers={"User-Agent": "brawldraft-meta-bot"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def lst(x): return x if isinstance(x, list) else (x or {}).get("list", [])
def load(p, d):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d
def fix(n): return n.title() if n.isupper() else n   # "SPIKE" -> "Spike"
def r1(x): return round(x, 1)

def main():
    brawlers, maps = lst(get("/brawlers")), lst(get("/maps"))
    names = {b["id"]: fix(b["name"]) for b in brawlers}
    know = load("assets/draft_knowledge.json", {})
    map_es = load("assets/map_names_es.json", {})     # {"Hard Rock Mine": "Mina rocosa"}
    mode_es = load("assets/mode_names_es.json", {})   # {"Brawl Ball": "Balón Brawl"}

    roles = {}
    for b in brawlers:
        c = b.get("class"); c = c.get("name") if isinstance(c, dict) else c
        if c: roles[names[b["id"]]] = ROLES.get(str(c).lower(), str(c))
    roles.update(know.get("roles", {}))

    mode_acc, maps_out = {}, {}
    for m in maps:
        gm = m.get("gameMode"); mode = gm.get("name") if isinstance(gm, dict) else gm
        if not mode: continue
        mode = mode_es.get(mode, mode); mname = map_es.get(m.get("name"), m.get("name"))
        wr_map = {}
        for s in m.get("stats") or []:
            n, wr = names.get(s.get("brawler")), s.get("winRate")
            if n is None or wr is None: continue
            wr, use = float(wr), float(s.get("useRate") or 0) or 1.0
            wr_map[n] = r1(wr)
            acc = mode_acc.setdefault(mode, {}).setdefault(n, [0.0, 0.0]); acc[0] += wr * use; acc[1] += use
        if wr_map: maps_out[mname] = {"modo": mode, "wr": wr_map}
    if not mode_acc:
        sys.exit("La API no devolvió win rates: no se sobrescribe meta.json")

    sin_es = sorted({m.get("name") for m in maps if m.get("name") and m.get("name") not in map_es})
    if sin_es: print("Mapas SIN traducir (agregalos a assets/map_names_es.json):", ", ".join(sin_es))
    now = datetime.datetime.now(datetime.timezone.utc)
    meta = {mode: {n: {"wr_global": r1(a[0] / a[1])} for n, a in bs.items()} for mode, bs in mode_acc.items()}
    meta.update({"mapas": maps_out, "roles": roles, "synergies": know.get("synergies", {}),
                 "counters": know.get("counters", {}),
                 "_info": {"version": now.strftime("%Y.%m.%d.%H%M"), "updated": now.isoformat()}})
    os.makedirs("docs", exist_ok=True)
    with open("docs/meta.json", "w", encoding="utf-8") as f: json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"OK: {len(mode_acc)} modos, {len(maps_out)} mapas, {len(roles)} roles")

if __name__ == "__main__": main()
