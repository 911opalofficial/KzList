import json
import re
import time
from datetime import datetime, timezone, timedelta
from curl_cffi import requests

BASE_URL = "https://cybershoke.net"
API_LIST_URL = BASE_URL + "/api/api/v2/leaderboard/data"
API_MAIN_URL = BASE_URL + "/api/api/v2/main/data"
IMG_PREFIX = "https://cloud." + "cybershoke.net" + "/img/maps/2/"

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "application/json",
    "Origin": BASE_URL,
    "Referer": BASE_URL + "/ru/cs2/leaderboard/kz/maps",
}

KZ_MAP_PATTERN = re.compile(r"^(?:kz|bkz|skz|vnl|kzpro)_[a-z0-9_]+$", re.IGNORECASE)

def extract_kz_maps_from_tree(node, found_dict, current_tier=None):
    """Рекурсивно обходит JSON серверов и вытаскивает все KZ-карты с их тирами."""
    if isinstance(node, dict):
        # Пытаемся определить тир из названия категории (например "TIER 6-10 - HARD")
        for key in ("name", "title", "category", "group", "label"):
            val = node.get(key)
            if isinstance(val, str) and "TIER" in val.upper():
                m = re.search(r"TIER\s*(\d+)", val.upper())
                if m:
                    current_tier = int(m.group(1))

        # Проверяем, является ли сам объект описанием карты
        map_val = node.get("map") or node.get("map_name") or node.get("name")
        if isinstance(map_val, str) and KZ_MAP_PATTERN.match(map_val.strip()):
            m_name = map_val.strip()
            t_val = node.get("tier") or current_tier or 1
            try:
                t_int = int(t_val)
            except Exception:
                t_int = 1
            if m_name not in found_dict:
                found_dict[m_name] = t_int

        for v in node.values():
            extract_kz_maps_from_tree(v, found_dict, current_tier)

    elif isinstance(node, list):
        for item in node:
            if isinstance(item, str) and KZ_MAP_PATTERN.match(item.strip()):
                m_name = item.strip()
                if m_name not in found_dict:
                    found_dict[m_name] = current_tier or 1
            else:
                extract_kz_maps_from_tree(item, found_dict, current_tier)

def main():
    session = requests.Session(impersonate="chrome131")
    maps_dict = {}  # { "map_name": tier }

    # 1. Загружаем карты из API лидерборда (здесь самые точные тиры 1-9)
    print("1. Загружаем карты из лидерборда KZ...")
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
        if m_name:
            maps_dict[m_name] = int(item.get("tier") or 1)
    print(f"   Из лидерборда получено карт: {len(maps_dict)}")

    time.sleep(1)

    # 2. Загружаем общий каталог серверов main/data (здесь появляются самые свежие новинки)
    print("2. Проверяем общий список серверов (main/data) на наличие новинок...")
    try:
        resp_main = session.get(API_MAIN_URL, headers=HEADERS, timeout=30)
        if resp_main.status_code == 200:
            main_json = resp_main.json()
            server_maps = {}
            extract_kz_maps_from_tree(main_json, server_maps)
            added_from_main = 0
            for m_name, t_val in server_maps.items():
                if m_name not in maps_dict:
                    maps_dict[m_name] = t_val
                    added_from_main += 1
            print(f"   Из каталога серверов найдено KZ-карт: {len(server_maps)} (новых добавлено: {added_from_main})")
    except Exception as e:
        print("   Предупреждение при проверке main/data:", e)

    if not maps_dict:
        raise RuntimeError("Не удалось загрузить список карт!")

    results = []
    for map_name, tier in maps_dict.items():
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
