import json
from datetime import datetime, timezone, timedelta
from curl_cffi import requests

BASE_URL = "https://cybershoke.net"
API_LIST_URL = BASE_URL + "/api/api/v2/leaderboard/data"
IMG_PREFIX = "https://cloud." + "cybershoke.net" + "/img/maps/2/"

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "application/json",
    "Origin": BASE_URL,
    "Referer": BASE_URL + "/ru/cs2/leaderboard/kz/maps",
}

def main():
    session = requests.Session(impersonate="chrome131")
    
    print("Загружаем список всех KZ-карт с CYBERSHOKE...")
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
    
    resp = session.post(API_LIST_URL, headers=HEADERS, json=payload, timeout=30)
    resp.raise_for_status()
    data_json = resp.json()

    raw_list = data_json.get("list") or data_json.get("data", {}).get("list", [])
    print(f"Найдено карт: {len(raw_list)}")

    if not raw_list:
        raise RuntimeError("Список карт пуст!")

    results = []
    seen_maps = set()

    for item in raw_list:
        map_name = item.get("map")
        if not map_name or map_name in seen_maps:
            continue
        seen_maps.add(map_name)
        
        tier = int(item.get("tier") or 1)
        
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
    
    print(f"Готово! Сохранено карт в каталог: {len(results)}.")

if __name__ == "__main__":
    main()
