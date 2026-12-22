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

KZ_MAP_PATTERN = re.compile(r"^(?:kz|bkz|skz|vnl|kzpro|xc|kzr|kz_)[a-z0-9_-]+$", re.IGNORECASE)

def extract_kz_maps_from_tree(node, found_dict, current_tier=None):
    """Находит все KZ-карты в общем списке серверов main/data."""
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

def find_tier_in_response(node, target_map=None):
    """Ищет tier строго в объекте самой карты, игнорируя таблицу рекордов игроков."""
    if isinstance(node, dict):
        # 1. Если в словаре есть имя карты и поле tier — это точно объект самой карты
        m_name = node.get("map") or node.get("name") or node.get("map_name")
        if isinstance(m_name, str) and (target_map is None or m_name.lower() == target_map.lower()):
            for key in ("tier", "map_tier"):
                if node.get(key) is not None:
                    try:
                        t_int = int(node[key])
                        if 1 <= t_int <= 9:
                            return t_int
                    except Exception:
                        pass

        # 2. Проверяем вложенный блок "map", если он является словарём
        if isinstance(node.get("map"), dict):
            res = find_tier_in_response(node["map"], target_map)
            if res is not None:
                return res

        # 3. Обходим остальные ключи, пропуская списки игроков (list, top, records, players)
        for k, v in node.items():
            if k in ("list", "top", "records", "players", "users", "history"):
                continue
            res = find_tier_in_response(v, target_map)
            if res is not None:
                return res

    elif isinstance(node, list):
        for item in node:
            res = find_tier_in_response(item, target_map)
            if res is not None:
                return res
    return None

def fetch_exact_map_tier(session, map_name):
    """Точный запрос со страницы карты: {"map": map_name, "mode": 18}."""
    try:
        resp = session.post(
            API_MAP_URL,
            headers=HEADERS,
            json={"map": map_name, "mode": 18},
            timeout=15
        )
        if resp.status_code == 200:
            tier = find_tier_in_response(resp.json(), map_name)
            if tier:
                print(f"   [API map] {map_name} -> Tier {tier}")
                return tier
    except Exception as e:
        print(f"   [API map] Ошибка для {map_name}: {e}")
    return None

def main():
    session = requests.Session(impersonate="chrome131")
    server_maps = {}
    lb_maps = {}

    # 1. Загружаем список серверов main/data
    print("1. Проверяем список серверов (main/data)...")
    try:
        resp_main = session.get(API_MAIN_URL, headers=HEADERS, timeout=30)
        if resp_main.status_code == 200:
            extract_kz_maps_from_tree(resp_main.json(), server_maps)
            print(f"   Из каталога серверов найдено KZ-карт: {len(server_maps)}")
    except Exception as e:
        print("   Предупреждение при проверке main/data:", e)

    time.sleep(1)

    # 2. Загружаем основной список лидерборда KZ
    print("2. Загружаем основной список лидерборда (leaderboard/data)...")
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

    # 3. Для всех новинок вне общего лидерборда запрашиваем {"map": name, "mode": 18}
    final_maps = dict(lb_maps)
    new_maps = [m for m in server_maps if m not in final_maps]
    print(f"3. Новых карт вне общего лидерборда: {len(new_maps)}")

    for m_name in new_maps:
        exact_tier = fetch_exact_map_tier(session, m_name)
        final_maps[m_name] = exact_tier if exact_tier else server_maps[m_name]
        time.sleep(0.5)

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
