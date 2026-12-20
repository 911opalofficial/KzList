import json
import re
import time
from datetime import datetime, timezone, timedelta
from curl_cffi import requests

BASE_URL = "https://cybershoke.net"
API_LIST_URL = BASE_URL + "/api/api/v2/leaderboard/data"
API_MAP_URL = BASE_URL + "/api/api/v2/leaderboard/map"
API_MAIN_URL = BASE_URL + "/api/api/v2/main/data"
IMG_PREFIX = "https://cloud." + "cybershoke.net" + "/img/maps/2/"

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "application/json",
    "Origin": BASE_URL,
    "Referer": BASE_URL + "/ru/cs2/leaderboard/kz/maps",
}

# Ручные уточнения тиров для самых свежих релизов (пока их нет в общем лидерборде)
TIER_OVERRIDES = {
    "bkz_goldbhop": 2,
    "kz_azure": 4,
    "kz_forgotten": 4,
    "kz_mjs_tumoraxith": 8,
    "kz_mjs_pestiaxith": 9,
}

KZ_MAP_PATTERN = re.compile(r"^(?:kz|bkz|skz|vnl|kzpro|xc|kzr|kz_)[a-z0-9_-]+$", re.IGNORECASE)

def extract_kz_maps_from_tree(node, found_dict, current_tier=None):
    """Рекурсивно обходит JSON серверов и вытаскивает все KZ-карты."""
    if isinstance(node, dict):
        for key in ("name", "title", "category", "group", "label", "mode_name"):
            val = node.get(key)
            if isinstance(val, str) and "TIER" in val.upper():
                m = re.search(r"TIER\s*(\d+)", val.upper())
                if m:
                    current_tier = int(m.group(1))

        for k, v in node.items():
            if isinstance(v, str):
                candidate = v.strip()
                if KZ_MAP_PATTERN.match(candidate) and not candidate.startswith("http"):
                    t_val = node.get("tier") or current_tier or 1
                    try:
                        t_int = int(t_val)
                    except Exception:
                        t_int = 1
                    if candidate not in found_dict:
                        found_dict[candidate] = t_int
            elif isinstance(v, (dict, list)):
                extract_kz_maps_from_tree(v, found_dict, current_tier)

    elif isinstance(node, list):
        for item in node:
            if isinstance(item, str):
                candidate = item.strip()
                if KZ_MAP_PATTERN.match(candidate) and not candidate.startswith("http"):
                    if candidate not in found_dict:
                        found_dict[candidate] = current_tier or 1
            else:
                extract_kz_maps_from_tree(item, found_dict, current_tier)

def fetch_single_map_tier(session, map_name):
    """Пробует получить точный тир со страницы конкретной карты."""
    try:
        resp = session.post(
            API_MAP_URL,
            headers=HEADERS,
            json={"map": map_name, "mode": 18, "id_games": "2"},
            timeout=15
        )
        if resp.status_code == 200:
            raw = resp.json()
            data_block = raw.get("data") if isinstance(raw.get("data"), dict) else raw
            map_obj = data_block.get("map")
            if isinstance(map_obj, dict) and map_obj.get("tier"):
                return int(map_obj["tier"])
    except Exception:
        pass
    return None

def main():
    session = requests.Session(impersonate="chrome131")
    server_maps = {}
    lb_maps = {}

    # 1. Загружаем общий каталог серверов main/data
    print("1. Проверяем общий список серверов (main/data)...")
    try:
        resp_main = session.get(API_MAIN_URL, headers=HEADERS, timeout=30)
        if resp_main.status_code == 200:
            extract_kz_maps_from_tree(resp_main.json(), server_maps)
            print(f"   Из каталога серверов найдено KZ-карт: {len(server_maps)}")
    except Exception as e:
        print("   Предупреждение при проверке main/data:", e)

    time.sleep(1)

    # 2. Загружаем точные тиры из лидерборда KZ
    print("2. Загружаем точные тиры из лидерборда KZ...")
    payload = {
        "category": None,
        "id_games": "2",
        "map": None,
        "mode": 18,
        "only_friends": False,
        "only_pro": False,
        "season": 0,
        "steamid64": None,
        "sub_type": 0,
        "type": 1
    }
    resp_lb = session.post(API_LIST_URL, headers=HEADERS, json=payload, timeout=30)
    resp_lb.raise_for_status()
    lb_json = resp_lb.json()
    raw_lb_list = lb_json.get("list") or lb_json.get("data", {}).get("list", [])
    
    for item in raw_lb_list:
        m_name = item.get("map")
        if m_name and item.get("tier"):
            lb_maps[m_name] = int(item["tier"])
    print(f"   Из лидерборда получено карт с точным тиром: {len(lb_maps)}")

    # 3. Объединяем и для новых карт (которых ещё нет в lb_maps) пробуем узнать точный тир точечно
    final_maps = dict(lb_maps)
    for m_name, approx_tier in server_maps.items():
        if m_name not in final_maps:
            if m_name in TIER_OVERRIDES:
                final_maps[m_name] = TIER_OVERRIDES[m_name]
            else:
                exact_tier = fetch_single_map_tier(session, m_name)
                final_maps[m_name] = exact_tier if exact_tier else approx_tier
                time.sleep(0.5)

    # Применяем ручные переопределения поверх всего, если в лидерборде ещё не обновилось
    for m_name, override_tier in TIER_OVERRIDES.items():
        if m_name in final_maps and m_name not in lb_maps:
            final_maps[m_name] = override_tier

    if not final_maps:
        raise RuntimeError("Не удалось загрузить список карт!")

    results = []
    for map_name, tier in final_maps.items():
        results.append({
            "name": map_name,
            "tier": tier,
            "image": IMG_PREFIX + str(map_name) + ".jpg"
        })

    msk_time = datetime.now(timezone(timedelta(hours=3))).strftime("%d.%m.%Y %H:%M МСК")
    
    output = {
        "updated_at": msk_time,
        "maps": results
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    
    print(f"Готово! Всего сохранено карт в data.json: {len(results)}.")

if __name__ == "__main__":
    main()
