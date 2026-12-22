import json
import re
import time
from datetime import datetime, timezone, timedelta
from curl_cffi import requests

BASE_URL = "https://cybershoke.net"
API_LIST_URL = BASE_URL + "/api/api/v2/leaderboard/data"
API_MAP_URL = BASE_URL + "/api/api/v2/leaderboard/map"
API_MAIN_URL = BASE_URL + "/api/api/v2/main/data"
MAP_PAGE_URL = BASE_URL + "/ru/cs2/leaderboard/kz/maps/"
IMG_PREFIX = "https://cloud." + "cybershoke.net" + "/img/maps/2/"

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "application/json",
    "Origin": BASE_URL,
    "Referer": BASE_URL + "/ru/cs2/leaderboard/kz/maps",
}

PAGE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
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

def find_tier_in_response(node):
    """Рекурсивно ищет числовое значение tier (1-9) в JSON-ответе."""
    if isinstance(node, dict):
        for key in ("tier", "map_tier"):
            val = node.get(key)
            if val is not None:
                try:
                    t_int = int(val)
                    if 1 <= t_int <= 9:
                        return t_int
                except Exception:
                    pass
        for v in node.values():
            res = find_tier_in_response(v)
            if res is not None:
                return res
    elif isinstance(node, list):
        for item in node:
            res = find_tier_in_response(item)
            if res is not None:
                return res
    return None

def scrape_tier_from_map_page(session, map_name):
    """Достаёт тир напрямую со страницы карты на сайте CYBERSHOKE."""
    url = MAP_PAGE_URL + map_name
    try:
        resp = session.get(url, headers=PAGE_HEADERS, timeout=20)
        if resp.status_code == 200:
            html = resp.text

            # 1. Ищем прямую ссылку на иконку тира на странице (например /tiers/6.svg)
            m_svg = re.search(r"/tiers/([1-9])\.svg", html)
            if m_svg:
                tier = int(m_svg.group(1))
                print(f"   [Страница] {map_name} -> найден значок tiers/{tier}.svg (Tier {tier})")
                return tier

            # 2. Ищем JSON-данные в Next.js / Nuxt состоянии страницы ("tier":6 или \"tier\":6)
            m_json = re.search(r'\\?"(?:map_)?tier\\?"\s*:\s*([1-9])', html)
            if m_json:
                tier = int(m_json.group(1))
                print(f"   [Страница] {map_name} -> найдено в данных страницы (Tier {tier})")
                return tier

            # 3. Ищем текстовую подпись "Tier 6" или "Тир 6"
            m_txt = re.search(r"(?:Tier|Тир)\s*([1-9])", html, re.IGNORECASE)
            if m_txt:
                tier = int(m_txt.group(1))
                print(f"   [Страница] {map_name} -> найдено в тексте (Tier {tier})")
                return tier
    except Exception as e:
        print(f"   [Страница] Ошибка загрузки {url}: {e}")

    # Резерв: пробуем API страницы карты с разными вариантами sub_type/type
    for st in (0, 1, 2):
        try:
            resp_api = session.post(
                API_MAP_URL,
                headers=HEADERS,
                json={
                    "category": None,
                    "id_games": "2",
                    "map": map_name,
                    "mode": 18,
                    "only_friends": False,
                    "only_pro": False,
                    "season": 0,
                    "steamid64": None,
                    "sub_type": st,
                    "type": 1
                },
                timeout=15
            )
            if resp_api.status_code == 200:
                t = find_tier_in_response(resp_api.json())
                if t:
                    print(f"   [API карты] {map_name} -> Tier {t}")
                    return t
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

    # 3. Для всех новинок, которых ещё нет в общем лидерборде, парсим тир напрямую с сайта
    final_maps = dict(lb_maps)
    new_maps_to_scrape = [m for m in server_maps if m not in final_maps]
    print(f"3. Новых карт вне лидерборда для проверки на сайте: {len(new_maps_to_scrape)}")

    for m_name in new_maps_to_scrape:
        approx_tier = server_maps[m_name]
        scraped_tier = scrape_tier_from_map_page(session, m_name)
        final_maps[m_name] = scraped_tier if scraped_tier else approx_tier
        time.sleep(0.8)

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
