"""Пул API-ключей для mute_bot: несколько ключей на одного провайдера/модель, личные и общие.

Идея:
  • scope="global"   — ключ работает для всех запросов бота;
  • scope="personal" — ключ только для запросов его владельца (главного админа), имеет приоритет;
  • model="" — ключ подходит для любой модели провайдера, иначе только для указанной;
  • при лимите/квоте (429, quota) ключ уходит на «охлаждение» и берётся следующий;
  • при 401/403 ключ отключается (неверный/отозванный) до ручного включения.
Модуль не знает про Telegram и сеть — только хранит ключи и выбирает очередь попыток.
"""
import json
import os
import secrets
import tempfile
import time
from typing import Callable

RATE_COOLDOWN = 60            # сек: обычный 429 (лимит в минуту)
QUOTA_COOLDOWN = 6 * 3600     # сек: исчерпана дневная/месячная квота
ERROR_COOLDOWN = 30           # сек: 5xx и прочие сбои
QUOTA_WORDS = ("quota", "exhausted", "billing", "insufficient", "credit", "per day", "daily", "limit exceeded")


def mask(key: str) -> str:
    key = key or ""
    return key[:4] + "…" + key[-4:] if len(key) > 10 else "…" * bool(key)


class KeyPool:
    def __init__(self, path: str = "key_pool.json", on_change: Callable[[], None] | None = None):
        self.path = path
        self.on_change = on_change
        self.keys: list[dict] = []
        self.load()

    # ---------- хранение ----------
    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.keys = [k for k in data.get("keys", []) if k.get("key") and k.get("pid")]
        except (OSError, ValueError):
            self.keys = []

    def export(self) -> dict:
        return {"keys": self.keys}

    def import_state(self, data: dict, overwrite: bool = False) -> bool:
        """Для восстановления из копии: по умолчанию только добавляет недостающие ключи."""
        new = [k for k in (data or {}).get("keys", []) if k.get("key") and k.get("pid")]
        if overwrite:
            self.keys = new
        else:
            have = {k["key"] for k in self.keys}
            added = [k for k in new if k["key"] not in have]
            if not added:
                return False
            self.keys.extend(added)
        self.save(notify=False)
        return True

    def save(self, notify: bool = True) -> None:
        d = os.path.dirname(os.path.abspath(self.path))
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.export(), f, ensure_ascii=False)
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        if notify and self.on_change:
            self.on_change()

    # ---------- управление ----------
    def add(self, pid: str, key: str, owner: int, scope: str = "global", label: str = "",
            model: str = "") -> dict:
        key = key.strip()
        if not key or len(key) < 8 or any(c.isspace() for c in key):
            raise ValueError("Ключ выглядит неправильно")
        if scope not in ("global", "personal"):
            raise ValueError("scope: global или personal")
        if any(k["key"] == key and k["pid"] == pid and k["scope"] == scope
               and (scope == "global" or k["owner"] == owner) for k in self.keys):
            raise ValueError("Такой ключ уже добавлен")
        item = {"id": secrets.token_hex(3), "pid": pid, "key": key, "scope": scope, "owner": int(owner),
                "label": (label or "").strip()[:40], "model": (model or "").strip(), "enabled": True,
                "added": int(time.time()), "cool_until": 0, "last_err": "", "ok": 0, "fail": 0,
                "tokens": 0, "last_used": 0}
        self.keys.append(item)
        self.save()
        return item

    def get(self, kid: str) -> dict | None:
        return next((k for k in self.keys if k["id"] == kid), None)

    def remove(self, kid: str) -> bool:
        n = len(self.keys)
        self.keys = [k for k in self.keys if k["id"] != kid]
        if len(self.keys) != n:
            self.save()
            return True
        return False

    def update(self, kid: str, **fields) -> dict | None:
        k = self.get(kid)
        if not k:
            return None
        for name in ("label", "model", "enabled", "scope"):
            if name in fields:
                k[name] = fields[name]
        if fields.get("enabled"):                 # ручное включение снимает охлаждение и ошибку
            k["cool_until"], k["last_err"] = 0, ""
        self.save()
        return k

    def reset_cooldowns(self, pid: str | None = None) -> int:
        n = 0
        for k in self.keys:
            if (pid is None or k["pid"] == pid) and k["cool_until"]:
                k["cool_until"] = 0
                n += 1
        if n:
            self.save()
        return n

    # ---------- выбор ключа ----------
    def candidates(self, pid: str, uid: int | None = None, model: str = "",
                   is_main: bool = False, now: float | None = None) -> list[dict]:
        """Очередь ключей для попыток: личные ключи владельца → общие. Внутри группы — наименее
        недавно использованные первыми (равномерная нагрузка). Ключи на охлаждении пропускаются."""
        now = now or time.time()

        def fits(k: dict) -> bool:
            if k["pid"] != pid or not k.get("enabled", True) or k.get("cool_until", 0) > now:
                return False
            return not k.get("model") or k["model"] == model

        mine = [k for k in self.keys if fits(k) and k["scope"] == "personal"
                and is_main and uid is not None and k["owner"] == uid]
        shared = [k for k in self.keys if fits(k) and k["scope"] == "global"]
        order = lambda k: (0 if k.get("model") == model and model else 1, k.get("last_used", 0))
        return sorted(mine, key=order) + sorted(shared, key=order)

    def has_keys(self, pid: str) -> bool:
        return any(k["pid"] == pid and k.get("enabled", True) for k in self.keys)

    # ---------- результаты попыток ----------
    def mark_ok(self, kid: str, tokens: int = 0) -> None:
        k = self.get(kid)
        if not k:
            return
        k["ok"] += 1
        k["tokens"] += int(tokens or 0)
        k["last_used"] = time.time()
        if k["last_err"] or k["cool_until"]:
            k["last_err"], k["cool_until"] = "", 0
        self._lazy_save()

    def mark_fail(self, kid: str, status: int | None, text: str = "") -> str:
        """Возвращает, что случилось: 'rate' | 'quota' | 'dead' | 'error' — вызывающий решает, идти ли дальше."""
        k = self.get(kid)
        if not k:
            return "error"
        low = (text or "").lower()
        now = int(time.time())
        k["fail"] += 1
        k["last_used"] = time.time()
        k["last_err"] = f"{status or '—'}: {(text or '')[:120]}"
        if status in (401, 403) and not any(w in low for w in QUOTA_WORDS):
            k["enabled"] = False
            kind = "dead"
        elif status == 429 or any(w in low for w in QUOTA_WORDS):
            quota = any(w in low for w in QUOTA_WORDS)
            k["cool_until"] = now + (QUOTA_COOLDOWN if quota else RATE_COOLDOWN)
            kind = "quota" if quota else "rate"
        else:
            k["cool_until"] = now + ERROR_COOLDOWN
            kind = "error"
        self.save()
        return kind

    _dirty_at = 0.0

    def _lazy_save(self) -> None:
        """Статистику успешных запросов пишем не чаще раза в 20 сек — не долбим диск."""
        if time.time() - self._dirty_at > 20:
            self._dirty_at = time.time()
            self.save(notify=False)

    # ---------- для UI ----------
    def view(self, uid: int, is_main: bool) -> list[dict]:
        """Список для админки: ключи замаскированы. Чужие личные ключи не показываем."""
        now = time.time()
        out = []
        for k in self.keys:
            if k["scope"] == "personal" and k["owner"] != uid:
                continue
            if k["scope"] == "global" and not is_main:
                continue
            state = ("off" if not k.get("enabled", True)
                     else "cool" if k.get("cool_until", 0) > now else "ok")
            out.append({"id": k["id"], "pid": k["pid"], "scope": k["scope"], "label": k["label"],
                        "model": k["model"], "key": mask(k["key"]), "state": state,
                        "cool_left": max(0, int(k.get("cool_until", 0) - now)),
                        "last_err": k["last_err"], "ok": k["ok"], "fail": k["fail"],
                        "tokens": k["tokens"], "added": k["added"]})
        return out
