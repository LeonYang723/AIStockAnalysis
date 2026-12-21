
"""
美股新聞標題翻譯：MyMemory + OpenCC
支援持久化快取、429 限流保護與請求間隔。
"""

import json
import time
from pathlib import Path

import requests

MYMEMORY_URL = "https://api.mymemory.translated.net/get"
MYMEMORY_EMAIL = ""

ROOT = Path(__file__).resolve().parents[1]
CACHE_FILE = ROOT / "docs" / "data" / "us_news_translation_cache.json"

REQUEST_INTERVAL = 1.5
MAX_CACHE_ENTRIES = 2000

_opencc_converter = None


def _get_opencc_converter():
    global _opencc_converter
    if _opencc_converter is None:
        from opencc import OpenCC
        _opencc_converter = OpenCC("s2twp")
    return _opencc_converter


def _to_traditional(text):
    if not text:
        return text
    try:
        return _get_opencc_converter().convert(text)
    except Exception as e:
        print(f"[美股新聞翻譯] OpenCC 轉換失敗: {e}")
        return text


def _load_cache():
    if not CACHE_FILE.exists():
        return {}

    try:
        with CACHE_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError) as e:
        print(f"[美股新聞翻譯] 讀取快取失敗: {e}")
        return {}


def _save_cache(cache):
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)

    # 保留最近加入的翻譯結果，避免無限制增長。
    cache = dict(list(cache.items())[-MAX_CACHE_ENTRIES:])

    temp_file = CACHE_FILE.with_suffix(".tmp")
    with temp_file.open("w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)

    temp_file.replace(CACHE_FILE)


def translate_en_to_zh(text):
    """翻譯單一英文標題。"""
    if not text:
        return text

    params = {
        "q": text[:490],
        "langpair": "en|zh-TW",
    }

    if MYMEMORY_EMAIL:
        params["de"] = MYMEMORY_EMAIL

    resp = requests.get(
        MYMEMORY_URL,
        params=params,
        timeout=15,
    )
    resp.raise_for_status()

    data = resp.json()

    if data.get("responseStatus") != 200:
        raise RuntimeError(
            data.get("responseDetails")
            or "MyMemory 翻譯失敗"
        )

    translated = data["responseData"]["translatedText"]
    return _to_traditional(translated)


def translate_titles(titles):
    """
    批次翻譯新聞標題。
    成功翻譯會寫入快取。
    遇到 HTTP 429 時停止當次的新翻譯請求。
    """
    cache = _load_cache()
    results = []
    changed = False
    rate_limited = False
    new_requests = 0

    for title in titles:
        if not title:
            results.append(title)
            continue

        # 已翻譯過的標題不需要再次呼叫 API。
        if title in cache:
            results.append(cache[title])
            continue

        # 429 後仍允許使用快取，但不再發出新請求。
        if rate_limited:
            results.append(f"[翻譯暫時受限,顯示原文] {title}")
            continue

        try:
            if new_requests > 0:
                time.sleep(REQUEST_INTERVAL)

            new_requests += 1
            translated = translate_en_to_zh(title)

            cache[title] = translated
            results.append(translated)
            changed = True

        except requests.exceptions.HTTPError as e:
            status = (
                e.response.status_code
                if e.response is not None
                else None
            )

            if status == 429:
                rate_limited = True
                print(
                    "[美股新聞翻譯] MyMemory 回傳 429，"
                    "停止當次的新翻譯請求"
                )
            else:
                print(f"[美股新聞翻譯] HTTP 錯誤: {e}")

            results.append(f"[翻譯失敗,顯示原文] {title}")

        except Exception as e:
            print(f"[美股新聞翻譯] 翻譯失敗: {e}")
            results.append(f"[翻譯失敗,顯示原文] {title}")

    if changed:
        _save_cache(cache)

    print(
        f"[美股新聞翻譯] "
        f"標題 {len(titles)} 則，"
        f"新請求 {new_requests} 次，"
        f"快取總數 {len(cache)} 則"
    )

    return results
