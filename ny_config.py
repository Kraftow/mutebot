"""Общие настройки и состояние новогоднего модуля."""
import json
import os
from datetime import datetime, timezone

DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(DIR, "ny_state.json")
UPDATES_FILE = os.path.join(DIR, "ny_updates.json")


class Ctx:
    """Сюда setup() кладёт функции основного бота (ask_ai, set_text, audience и т.д.)."""
    tz = timezone.utc


C = Ctx()


def now() -> datetime:
    return datetime.now(C.tz)


def in_season() -> bool:
    """Сезон: с 1 декабря по 15 января. Потом модуль сам выключается."""
    n = now()
    return n.month == 12 or (n.month == 1 and n.day <= 15)


def load_state() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE_FILE)
    except Exception as e:
        print("newyear: не удалось сохранить state.json:", e)


def enabled() -> bool:
    """NEWYEAR=0 — выключено всегда, NEWYEAR=1 — включено всегда (без проверки даты).
    Иначе: включено, пока не выключили в админ-панели и идёт сезон."""
    env = os.getenv("NEWYEAR", "").strip().lower()
    if env in ("0", "off", "false", "no"):
        return False
    if env in ("1", "on", "true", "yes"):
        return True
    return bool(load_state().get("enabled", True)) and in_season()


def toggle() -> bool:
    st = load_state()
    st["enabled"] = not bool(st.get("enabled", True))
    save_state(st)
    return enabled()


def next_new_year() -> datetime | None:
    n = now()
    if n.month == 1:
        return None                      # Новый год уже наступил
    return datetime(n.year + 1, 1, 1, tzinfo=C.tz)


_upd_cache: dict = {"mtime": 0, "data": None}


def load_updates() -> dict:
    """updates.json читается заново при каждом изменении файла — перезапуск не нужен."""
    try:
        mt = os.path.getmtime(UPDATES_FILE)
        if _upd_cache["data"] is None or mt != _upd_cache["mtime"]:
            with open(UPDATES_FILE, encoding="utf-8") as f:
                _upd_cache["data"] = json.load(f)
            _upd_cache["mtime"] = mt
    except Exception as e:
        print("newyear: ошибка updates.json:", e)
        if _upd_cache["data"] is None:
            _upd_cache["data"] = {"title": "🎄 Обновление", "intro": "", "outro": "", "categories": []}
    return _upd_cache["data"]
