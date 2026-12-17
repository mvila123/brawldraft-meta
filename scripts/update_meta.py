import json, os, sys, datetime, urllib.request

API = "https://api.brawlapi.com/v1"

def get(path):
    req = urllib.request.Request(API + path, headers={"User-Agent": "BrawlDraft/3.1"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)

def lst(x):
    return x if isinstance(x, list) else (x or {}).get("list", [])

def load(p, d):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d

def fix(n):
    n = str(n).strip()
    return n if not n.isupper() else n.title()

def main():
    know = load("assets/draft_knowledge.json", {})
    roles = dict(know.get("roles", {}))
    synergies = know.get("synergies", {})
    counters = know.get("counters", {})

    # 1) roster completo
    try:
        brawlers_raw = lst(get("/brawlers"))
    except Exception as e:
        print("API /brawlers falló:", e)
        sys.exit(1)

    names_by_id = {}
    brawler_meta = {}
    for b in brawlers_raw:
        bid = b.get("id")
        name = fix(b.get("name"))
        names_by_id[bid] = name
        c = b.get("class")
        cname = c.get("name") if isinstance(c, dict) else c
        if cname and name not in roles:
            roles[name] = str(cname)
        brawler_meta[name] = {"wr_global": None, "wr_modes": {}, "wr_maps": {}}

    # 2) stats por modo y por mapa (detalle por mapa)
    mode_acc = {}
    map_acc = {}
    map_mode = {}

    try:
        maps = lst(get("/maps"))
        for m in maps[:60]:
            mid = m.get("id")
            mname = m.get("name")
            try:
                det = get(f"/maps/{mid}")
            except Exception:
                continue
            gm = det.get("gameMode")
            mode = gm.get("name") if isinstance(gm, dict) else gm
            if not mode or not mname:
                continue
            map_mode[mname] = mode
            for s in det.get("stats") or []:
                raw_b = s.get("brawler")
                n = names_by_id.get(raw_b) or fix(raw_b)
                wr = s.get("winRate")
                if n is None or wr is None or n not in brawler_meta:
                    continue
                wr = float(wr)
                use = float(s.get("useRate") or 0) or 1.0

                mode_acc.setdefault(mode, {}).setdefault(n, [0.0, 0.0])
                mode_acc[mode][n][0] += wr * use
                mode_acc[mode][n][1] += use

                map_acc.setdefault(mname, {}).setdefault(n, [0.0, 0.0])
                map_acc[mname][n][0] += wr * use
                map_acc[mname][n][1] += use
    except Exception as e:
        print("API /maps falló:", e)

    # 3) volcar SIN mezclar modos
    for mode, bs in mode_acc.items():
        for n, acc in bs.items():
            if acc[1] > 0 and n in brawler_meta:
                brawler_meta[n]["wr_modes"][mode] = round(acc[0] / acc[1], 1)

    for mname, bs in map_acc.items():
        for n, acc in bs.items():
            if acc[1] > 0 and n in brawler_meta:
                brawler_meta[n]["wr_maps"][mname] = round(acc[0] / acc[1], 1)

    # wr_global = promedio ponderado de SUS propios modos, nunca de otros
    for n, data in brawler_meta.items():
        vals = list(data["wr_modes"].values()) or list(data["wr_maps"].values())
        data["wr_global"] = round(sum(vals) / len(vals), 1) if vals else 50.0

    meta = {
        "version": datetime.datetime.utcnow().strftime("%Y.%m.%d.%H%M"),
        "updated": datetime.datetime.utcnow().isoformat() + "Z",
        "source": "BrawlAPI + draft_knowledge",
        "brawlers": brawler_meta,
        "maps": {m: {"mode": md} for m, md in map_mode.items()},
        "roles": roles,
        "synergies": synergies,
        "counters": counters,
    }

    os.makedirs("docs", exist_ok=True)
    with open("docs/meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"OK: {len(brawler_meta)} brawlers, {len(mode_acc)} modos, {len(map_acc)} mapas")

if __name__ == "__main__":
    main()