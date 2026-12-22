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

KZ_MAP_PATTERN = re.compile(r"^(?:kz|bkz|skz|vnl|kzpro|xc|kzr|kz_)[a-z0-9_-]+$", re.IGNORECASE)

def extract_kz_maps_from_tree(node, found_dict, current_tier=None):
    """Резервный обход main/data только для карт, которых ещё вообще нет в leaderboard/data."""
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

def main():
    session = requests.Session(impersonate="chrome131")
    final_maps = {}

    # 1. Основной источник: тот самый запрос 17.19 КБ со страницы /kz/maps
    print("1. Загружаем полный каталог карт с точными тирами (leaderboard/data)...")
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
            final_maps[m_name] = int(item.get("tier") or 1)

    print(f"   Получено карт из leaderboard/data: {len(final_maps)}")
    for check_map in ("bkz_fapzor", "kz_evelor", "bkz_goldbhop", "kz_mjs_pestiaxith"):
        if check_map in final_maps:
            print(f"   Проверка {check_map}: Tier {final_maps[check_map]}")

    time.sleep(1)

    # 2. Резерв: если карта только что вышла на сервере и её ещё нет в leaderboard/data
    try:
        resp_main = session.get(API_MAIN_URL, headers=HEADERS, timeout=30)
        if resp_main.status_code == 200:
            server_maps = {}
            extract_kz_maps_from_tree(resp_main.json(), server_maps)
            added = 0
            for m_name, approx_tier in server_maps.items():
                if m_name not in final_maps:
                    final_maps[m_name] = approx_tier
                    added += 1
            print(f"2. Дополнительно найдено в main/data (ещё не в лидерборде): {added}")
    except Exception as e:
        print("   Предупреждение при проверке main/data:", e)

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
