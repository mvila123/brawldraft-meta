import json, os, sys, datetime, urllib.request

API = "https://api.brawlapi.com/v1"

def get(path):
    req = urllib.request.Request(API + path, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def lst(x): return x if isinstance(x, list) else (x or {}).get("list", [])
def load(p, d):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d
def fix(n): return str(n).title() if str(n).isupper() else str(n)
def r1(x): return round(x, 1)

# DATOS DE RESPALDO: Si la API falla, usamos esto para que tu app tenga datos.
FALLBACK_DATA = {
    "Brawl Ball": {"Spike": {"wr_global": 58.5}, "Frank": {"wr_global": 56.2}, "Shelly": {"wr_global": 54.0}, "Bull": {"wr_global": 53.5}},
    "Gem Grab": {"Poco": {"wr_global": 57.3}, "Gene": {"wr_global": 56.0}, "Spike": {"wr_global": 55.4}, "Sandy": {"wr_global": 54.0}},
    "Heist": {"Colette": {"wr_global": 60.1}, "Chuck": {"wr_global": 58.0}, "Bull": {"wr_global": 56.0}},
    "Bounty": {"Piper": {"wr_global": 57.8}, "Belle": {"wr_global": 55.5}, "Brock": {"wr_global": 54.0}},
    "Hot Zone": {"Lou": {"wr_global": 59.0}, "Amber": {"wr_global": 56.4}, "Poco": {"wr_global": 55.0}},
    "Knockout": {"Piper": {"wr_global": 58.0}, "Gene": {"wr_global": 56.2}, "Angelo": {"wr_global": 55.0}}
}

def main():
    print("Iniciando actualización del Meta...")
    
    # 1. Cargar nuestras sinergias y counters manuales
    know = load("assets/draft_knowledge.json", {})
    roles = know.get("roles", {})
    
    mode_acc = {}
    api_success = False
    
    # 2. Intentar obtener datos reales de la API (BrawlAPI)
    try:
        print("Consultando BrawlAPI...")
        maps = lst(get("/maps"))
        
        # BrawlAPI no da stats en /maps, así que consultamos el detalle de 15 mapas al azar para no saturar
        mapas_a_consultar = maps[:15] 
        
        for m in mapas_a_consultar:
            map_id = m.get("id")
            try:
                detalle = get(f"/maps/{map_id}")
                gm = detalle.get("gameMode")
                mode = gm.get("name") if isinstance(gm, dict) else gm
                if not mode: continue
                
                for s in detalle.get("stats") or []:
                    n, wr = s.get("brawler"), s.get("winRate")
                    if n is None or wr is None: continue
                    
                    b_name = fix(n)
                    wr, use = float(wr), float(s.get("useRate") or 0) or 1.0
                    acc = mode_acc.setdefault(mode, {}).setdefault(b_name, [0.0, 0.0])
                    acc[0] += wr * use
                    acc[1] += use
            except Exception:
                continue # Si un mapa falla, pasamos al siguiente sin romper todo
                
        if mode_acc:
            api_success = True
            print("✅ Datos reales obtenidos de la API.")
    except Exception as e:
        print(f"⚠️ La API falló o bloqueó la conexión: {e}")

    # 3. Decidir qué datos usar (API Real o Respaldo)
    if not api_success:
        print("⚠️ Usando datos de respaldo (Fallback) para que la app funcione.")
        meta = FALLBACK_DATA
    else:
        meta = {mode: {n: {"wr_global": r1(a[0] / a[1])} for n, a in bs.items()} for mode, bs in mode_acc.items()}

    # 4. Fusionar con el conocimiento estratégico (sinergias, counters, roles)
    meta.update({
        "roles": roles, 
        "synergies": know.get("synergies", {}),
        "counters": know.get("counters", {}),
        "_info": {
            "version": datetime.datetime.now().strftime("%Y.%m.%d.%H%M"), 
            "updated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "source": "API Real" if api_success else "Fallback"
        }
    })

    # 5. Guardar el archivo
    os.makedirs("docs", exist_ok=True)
    with open("docs/meta.json", "w", encoding="utf-8") as f: 
        json.dump(meta, f, ensure_ascii=False, indent=1)
        
    print("¡Éxito! meta.json generado correctamente.")

if __name__ == "__main__": main()
