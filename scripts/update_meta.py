#!/usr/bin/env python3
"""Genera docs/meta.json: BrawlAPI (/brawlers, /maps) + assets/*.json. Solo stdlib."""
import datetime
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

API = "https://api.brawlapi.com/v1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIN_BRAWLERS_FAIL = 50      # por debajo no se escribe nada
MIN_BRAWLERS_WARN = 109

# Clave de modo canónica: SNAKE_CASE en MAYÚSCULAS (bug histórico #1).
MODE_ALIASES = {
    "GEMGRAB": "GEM_GRAB", "ATRAPAGEMAS": "GEM_GRAB", "BRAWLBALL": "BRAWL_BALL", "BALONBRAWL": "BRAWL_BALL",
    "HEIST": "HEIST", "ATRACO": "HEIST", "BOUNTY": "BOUNTY", "CAZAESTELAR": "BOUNTY",
    "HOTZONE": "HOT_ZONE", "ZONARESTRINGIDA": "HOT_ZONE", "KNOCKOUT": "KNOCKOUT", "NOQUEO": "KNOCKOUT",
}
GENERIC_DEFAULT = {"walls": "medium", "bushes": "medium", "openness": "medium", "objective": "none"}


def path(*p):
    return os.path.join(ROOT, *p)


def load(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def strip_accents(s):
    s = unicodedata.normalize("NFD", str(s))
    return "".join(c for c in s if not unicodedata.combining(c))


def key(s):
    """Misma normalización que Kotlin y Dart."""
    s = strip_accents(s).upper().replace("&", "_AND_")
    return re.sub(r"[^A-Z0-9]+", "_", s).strip("_")


def normalize_mode(s):
    if not s:
        return ""
    s = strip_accents(s)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)          # gemGrab -> gem_Grab
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").upper()
    return MODE_ALIASES.get(s.replace("_", ""), s)


def pretty(n):
    return n.title() if n.isupper() else n


def get(p, tries=4):
    last = "?"
    for i in range(tries):
        try:
            req = urllib.request.Request(API + p, headers={"User-Agent": "brawldraft-meta-bot"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:
            last = type(e).__name__
        time.sleep(5 * (i + 1))
    sys.exit("BrawlAPI %s fallo: %s" % (p, last))


def lst(x):
    return x if isinstance(x, list) else (x or {}).get("list", [])


def infer_tags(name, desc):
    t = (str(name) + " " + str(desc)).lower()
    tags = set()

    def has(*words):
        return any(w in t for w in words)

    if "wall" in t and has("destroy", "break", "knock down", "demolish"):
        tags.add("wall_break")
    if "bush" in t:
        tags.add("bush_clear" if has("destroy", "remove", "clear", "burn") else "bush_control")
    if has("reveal", "spot", "detect", "highlight", "marks "):
        tags.add("reveal")
    if has("heal", "restore", "regenerat", "recover"):
        tags.update(["heal", "sustain"])
    if has("shield", "damage reduction", "reduces damage", "invulnerab", "immune"):
        tags.add("shield")
    if "slow" in t:
        tags.add("slow")
    if has("stun", "freeze", "root", "immobil"):
        tags.add("stun")
    if has("knock back", "knockback", "push", "pull", "throw"):
        tags.add("knockback")
    if has("dash", "charge forward", "lunge", "teleport", "blink"):
        tags.add("dash")
    if has("jump", "leap"):
        tags.add("jump")
    if has("speed", "faster", "movement"):
        tags.add("speed_boost")
    if "range" in t and has("increase", "extend", "longer", "more range"):
        tags.add("range_extend")
    if has("long range", "from a distance", "ranged", "poke"):
        tags.add("poke")
    if has("ammo", "reload"):
        tags.add("ammo_reload")
    if has("burst", "extra damage", "bonus damage", "explod", "high damage"):
        tags.add("burst")
    if has("area", "zone", "puddle", "trap", "turret", "cloud", "mine"):
        tags.add("area_denial")
    if has("safe", "objective", "gem carrier", "ball"):
        tags.add("objective_damage")
    return sorted(tags) or ["utility"]


def gear_items(b, *names):
    for n in names:
        v = b.get(n)
        if isinstance(v, list):
            return v
    return []


def parse_gears(b):
    def conv(items):
        return [{"name": g.get("name", ""), "tags": infer_tags(g.get("name", ""), g.get("description", ""))}
                for g in items if isinstance(g, dict) and g.get("name")]
    hyper = gear_items(b, "hyperCharges", "hypercharges", "hyper_charges")
    h = b.get("hyperCharge") or b.get("hypercharge")
    if not hyper and isinstance(h, dict):
        hyper = [h]
    gears = {"gadgets": conv(gear_items(b, "gadgets")), "star_powers": conv(gear_items(b, "starPowers", "star_powers"))}
    hc = conv(hyper)
    if hc:
        gears["hypercharge"] = hc[0]
    return gears


def main():
    brawlers_raw = lst(get("/brawlers"))
    maps_raw = lst(get("/maps"))
    know = load(path("assets", "draft_knowledge.json"), {})
    gear_notes = {key(k): v for k, v in load(path("assets", "gear_notes.json"), {}).items()}
    mtypes = load(path("assets", "map_types.json"), {})
    map_es = load(path("assets", "map_names_es.json"), {})
    mode_defaults_src = {normalize_mode(k): v for k, v in mtypes.get("mode_defaults", {}).items()}
    overrides = mtypes.get("overrides", {})

    ids, brawlers = {}, {}
    for b in brawlers_raw:
        n = pretty(str(b.get("name", "")).strip())
        if not n:
            continue
        ids[b.get("id")] = n
        gears = parse_gears(b)
        rec = {"released": bool(b.get("released", True)), "gears": gears, "wr_modes": {}, "wr_maps": {}}
        notes = (gear_notes.get(key(n)) or {}).get("by_map_type") or {}
        kn = {}
        for t in ("closed", "open"):
            e = notes.get(t) or {}
            g_ok = e.get("gadget") in [x["name"] for x in gears["gadgets"]]
            s_ok = e.get("star") in [x["name"] for x in gears["star_powers"]]
            if g_ok or s_ok:
                kn[t] = {k: e[k] for k, ok in (("gadget", g_ok), ("star", s_ok)) if ok}
            elif e:
                print("AVISO gear_notes: %s/%s con nombres que no existen en BrawlAPI" % (n, t))
        if kn:
            rec["kit_notes"] = kn
        brawlers[n] = rec
        c = b.get("class")
        c = c.get("name") if isinstance(c, dict) else c
        rec["_role"] = c

    acc = {}
    maps_out, untranslated = {}, set()
    for m in maps_raw:
        eng = str(m.get("name", "")).strip()
        gm = m.get("gameMode")
        mode = normalize_mode(gm.get("name") if isinstance(gm, dict) else (gm or m.get("mode")))
        if not eng or not mode or m.get("disabled") is True:
            continue
        mname = map_es.get(eng) or eng
        if eng not in map_es:
            untranslated.add(eng)
        base = dict(mode_defaults_src.get(mode, GENERIC_DEFAULT))
        base.update(overrides.get(eng, {}))
        base.update(overrides.get(mname, {}))
        maps_out[mname] = {"mode": mode, "walls": base.get("walls", "medium"), "bushes": base.get("bushes", "medium"),
                           "openness": base.get("openness", "medium"), "objective": base.get("objective", "none")}
        for s in m.get("stats") or []:
            # FIX: fallback si la API devuelve el nombre en lugar del ID, y validar que exista en brawlers.
            n = ids.get(s.get("brawler")) or pretty(str(s.get("brawler", "")))
            wr = s.get("winRate")
            if n is None or wr is None or n not in brawlers:
                continue
            wr = float(wr)
            use = float(s.get("useRate") or 0) or 1.0
            brawlers[n]["wr_maps"][mname] = round(wr, 1)
            a = acc.setdefault(n, {"g": [0.0, 0.0], "modes": {}})
            a["g"][0] += wr * use
            a["g"][1] += use
            mm = a["modes"].setdefault(mode, [0.0, 0.0])
            mm[0] += wr * use
            mm[1] += use
    for n, a in acc.items():
        if a["g"][1]:
            brawlers[n]["wr_global"] = round(a["g"][0] / a["g"][1], 1)
        brawlers[n]["wr_modes"] = {md: round(v[0] / v[1], 1) for md, v in a["modes"].items() if v[1]}

    roles = {n: r["_role"] for n, r in brawlers.items() if r.get("_role")}
    roles.update(know.get("roles", {}))
    for r in brawlers.values():
        r.pop("_role", None)

    mode_defaults = {}
    for md in sorted(set(list(mode_defaults_src) + [v["mode"] for v in maps_out.values()])):
        d = dict(GENERIC_DEFAULT)
        d.update(mode_defaults_src.get(md, {}))
        d["mode"] = md
        mode_defaults[md] = d

    if len(brawlers) < MIN_BRAWLERS_FAIL or not acc:
        sys.exit("Datos insuficientes (%d brawlers, %d con WR): no se escribe meta.json" % (len(brawlers), len(acc)))
    bad = [m for r in brawlers.values() for m in r["wr_modes"] if not re.fullmatch(r"[A-Z0-9_]+", m)]
    if bad:
        sys.exit("Claves de modo no normalizadas: %s" % sorted(set(bad)))
    if len(brawlers) < MIN_BRAWLERS_WARN:
        print("AVISO: solo %d brawlers (se esperaban %d+)" % (len(brawlers), MIN_BRAWLERS_WARN))
    if untranslated:
        print("Mapas sin traducción ES (agregalos a assets/map_names_es.json): " + ", ".join(sorted(untranslated)))

    now = datetime.datetime.now(datetime.timezone.utc)
    meta = {
        "version": now.strftime("%Y.%m.%d.%H%M"),
        "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "BrawlAPI v5.0",
        "brawlers": dict(sorted(brawlers.items())),
        "maps": maps_out,
        "mode_defaults": mode_defaults,
        "roles": roles,
        "synergies": know.get("synergies", {}),
        "counters": know.get("counters", {}),
    }
    os.makedirs(path("docs"), exist_ok=True)
    with open(path("docs", "meta.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + "\n")
    print("OK: %d brawlers (%d con WR), %d mapas, %d modos" % (len(brawlers), len(acc), len(maps_out), len(mode_defaults)))


if __name__ == "__main__":
    main()