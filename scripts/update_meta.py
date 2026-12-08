import json, urllib.request, os
from datetime import datetime

API = "https://api.brawlapi.com/v1"

def fetch(endpoint):
    req = urllib.request.Request(API + endpoint, headers={'User-Agent': 'BrawlDraftBot'})
    with urllib.request.urlopen(req) as response:
        return json.loads(response.read().decode())

def run():
    print("Descargando datos de BrawlAPI...")
    try:
        brawlers_data = fetch("/brawlers")
        maps_data = fetch("/maps")
    except Exception as e:
        print(f"Error en la API: {e}")
        return

    brawlers_list = brawlers_data if isinstance(brawlers_data, list) else brawlers_data.get("list", [])
    maps_list = maps_data if isinstance(maps_data, list) else maps_data.get("list", [])
    
    # Diccionario para mapear IDs de la API con Nombres
    names = {b['id']: b['name'] for b in brawlers_list}
    out = {}
    acc = {}

    # 1. Procesar estadísticas de mapas
    for m in maps_list:
        map_name = m['name']
        for s in m.get('stats', []):
            n = names.get(s.get('brawler'))
            wr = s.get('winRate')
            if not n or wr is None: continue
            
            use = s.get('useRate', 1)
            if n not in out: out[n] = {"wr_global": 0, "wr_por_mapa": {}}
            out[n]["wr_por_mapa"][map_name] = round(float(wr), 1)
            
            if n not in acc: acc[n] = {"w": 0, "u": 0}
            acc[n]["w"] += float(wr) * float(use)
            acc[n]["u"] += float(use)

    # Calcular WR Global
    for n in out:
        if acc[n]["u"] > 0:
            out[n]["wr_global"] = round(acc[n]["w"] / acc[n]["u"], 1)

    if not out:
        print("No se encontraron estadísticas. Abortando para no sobrescribir.")
        return

    # 2. Leer nuestra sabiduría (draft_knowledge.json)
    try:
        with open('assets/draft_knowledge.json', 'r', encoding='utf-8') as f:
            knowledge = json.load(f)
    except Exception as e:
        print(f"Error leyendo draft_knowledge.json: {e}")
        knowledge = {}

    # 3. Fusionar todo
    meta = {
        "version": datetime.now().strftime("%Y.%m.%d.%H"),
        "updated": datetime.now().isoformat(),
        "source": "BrawlAPI + draft_knowledge",
        "brawlers": out,
        "roles": knowledge.get("roles", {}),
        "synergy_rules": knowledge.get("synergy_rules", {}),
        "counter_rules": knowledge.get("counter_rules", {}),
        "specific_synergies": knowledge.get("specific_synergies", {}),
        "specific_counters": knowledge.get("specific_counters", {})
    }

    # 4. Guardar en docs/meta.json
    os.makedirs('docs', exist_ok=True)
    with open('docs/meta.json', 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=2)
    
    print(f"¡Éxito! Se procesaron {len(out)} brawlers y se fusionó la sabiduría del coach.")

if __name__ == "__main__":
    run()
