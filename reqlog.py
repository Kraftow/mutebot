"""Журнал запросов пользователей к ИИ: хранение и группировка по датам."""
import time
from datetime import datetime, timedelta

PER_USER = 300      # сколько последних запросов храним на человека
KEEP_DAYS = 30      # старше — удаляем
TEXT_MAX = 500      # длиннее — обрезаем


def add(store: dict, uid: int, src: str, text: str) -> None:
    text = (text or "").strip()
    if not uid or not text:
        return
    if len(text) > TEXT_MAX:
        text = text[:TEXT_MAX] + "…"
    rows = store.setdefault(str(uid), [])
    rows.append([int(time.time()), src, text])
    prune(store)


def prune(store: dict) -> None:
    border = time.time() - KEEP_DAYS * 86400
    for key in list(store):
        store[key] = [r for r in store[key] if r[0] >= border][-PER_USER:]
        if not store[key]:
            del store[key]


def merge(store: dict, saved: dict) -> bool:
    """Добавляет записи из резервной копии, не теряя уже накопленные."""
    changed = False
    for key, rows in saved.items():
        have = {tuple(r) for r in store.get(key, [])}
        new = [r for r in rows if tuple(r) not in have]
        if new:
            store[key] = sorted(store.get(key, []) + new, key=lambda r: r[0])
            changed = True
    prune(store)
    return changed


def drop_oldest(store: dict) -> None:
    """Убирает пятую часть самых старых записей (если копия не влезает в лимит)."""
    stamps = sorted(r[0] for rows in store.values() for r in rows)
    if not stamps:
        return
    border = stamps[len(stamps) // 5]
    for key in list(store):
        store[key] = [r for r in store[key] if r[0] > border]
        if not store[key]:
            del store[key]


def users(store: dict) -> list[int]:
    """Кто делал запросы: сначала самые недавние."""
    return [int(k) for k in sorted(store, key=lambda k: store[k][-1][0], reverse=True)]


def days(store: dict, uid: int, tz) -> list[tuple[str, list]]:
    """[(ГГГГ-ММ-ДД, записи)], новые даты первыми."""
    out: dict[str, list] = {}
    for r in store.get(str(uid), []):
        out.setdefault(datetime.fromtimestamp(r[0], tz).strftime("%Y-%m-%d"), []).append(r)
    return sorted(out.items(), reverse=True)
