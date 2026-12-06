"""Мини-приложение «Claude Code» для Telegram (только Premium и админы).

Подключение в mute_bot.py, внутри run_webhook(), после app = web.Application():

    import ccapp
    ccapp.setup(app, dp, bot, TOKEN, WEBHOOK_BASE, ask_ai, has_full_ai, user_ai_pick, AI_PROVIDERS)

HTML-файл claude_code_app.html должен лежать рядом с ботом. Нужен webhook-режим (HTTPS-адрес).
Открыть приложение: команда /cc в чате с ботом.
"""
import hashlib
import hmac
import json
import os
import time
from urllib.parse import parse_qsl

from aiohttp import web
from aiogram.filters import Command
from aiogram.types import (BufferedInputFile, InlineKeyboardButton,
                           InlineKeyboardMarkup, MenuButtonWebApp, Message, WebAppInfo)

HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "claude_code_app.html")
MAX_MSGS, MAX_LEN, AUTH_TTL = 24, 12000, 86400

SYSTEM = (
    "Ты Claude Code — опытный программист-агент в Telegram-мини-приложении. Отвечай на языке пользователя, "
    "коротко и по делу. Весь код давай в блоках ```язык ... ``` и всегда полный, без обрыва на полуслове. "
    "Первой строкой каждого файла ставь комментарий с именем, например `# file: main.py` или `// file: app.js`; "
    "несколько файлов — отдельный блок на каждый. Перед кодом в 1–2 строках скажи, что делаешь, после — как запустить, "
    "если это неочевидно. При правке чужого кода верни файл целиком и перечисли, что изменил. "
    "Вне блоков кода допустимы только **жирный**, `инлайн-код` и списки через дефис, без заголовков и таблиц. "
    "Ты не можешь запускать команды или менять файлы пользователя — не утверждай, что что-то запустил."
)


def _user(init_data: str, token: str) -> dict | None:
    """Проверка подписи initData (https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app)."""
    try:
        data = dict(parse_qsl(init_data, keep_blank_values=True))
        got = data.pop("hash", "")
        check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
        key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        calc = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got) or time.time() - int(data.get("auth_date", 0)) > AUTH_TTL:
            return None
        return json.loads(data["user"])
    except Exception:
        return None


def setup(app, dp, bot, token, base_url, ask_ai, has_full_ai, user_ai_pick, providers) -> None:
    async def page(_: web.Request) -> web.Response:
        return web.FileResponse(HTML_PATH, headers={"Cache-Control": "no-cache"})

    async def auth(req: web.Request):
        u = _user(req.headers.get("X-Init-Data", ""), token)
        return u["id"] if u else None

    async def init(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        pick = user_ai_pick(uid)
        model = pick[1] if pick else "авто"
        return web.json_response({"ok": True, "premium": bool(has_full_ai(uid)), "model": model})

    async def chat(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        if not has_full_ai(uid):
            return web.json_response({"ok": False, "error": "Нужен Premium — команда /premium"})
        try:
            raw = (await req.json()).get("messages", [])
        except Exception:
            raw = []
        msgs = [{"role": m["role"], "content": str(m["content"])[:MAX_LEN]}
                for m in raw[-MAX_MSGS:]
                if isinstance(m, dict) and m.get("role") in ("user", "assistant") and m.get("content")]
        if not msgs or msgs[-1]["role"] != "user":
            return web.json_response({"ok": False, "error": "Пустой запрос"})
        answer = await ask_ai(msgs, SYSTEM, uid=uid, timeout=180, task="code")
        if answer.startswith("⚠️"):
            return web.json_response({"ok": False, "error": answer.lstrip("⚠️ ")[:300]})
        return web.json_response({"ok": True, "answer": answer})

    async def send(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or not has_full_ai(uid):
            return web.json_response({"ok": False, "error": "Нет доступа"}, status=403)
        body = await req.json()
        name = os.path.basename(str(body.get("name") or "code.txt"))[:60] or "code.txt"
        code = str(body.get("code") or "")[:200000]
        if not code.strip():
            return web.json_response({"ok": False, "error": "Файл пустой"})
        try:
            await bot.send_document(uid, BufferedInputFile(code.encode("utf-8"), filename=name))
        except Exception as e:
            return web.json_response({"ok": False, "error": f"Не отправилось: {e}"[:200]})
        return web.json_response({"ok": True})

    app.router.add_get("/cc", page)
    app.router.add_post("/api/cc/init", init)
    app.router.add_post("/api/cc/chat", chat)
    app.router.add_post("/api/cc/send", send)

    async def cmd_cc(m: Message) -> None:
        if m.chat.type != "private":
            return
        if not base_url:
            await m.answer("Мини-приложению нужен webhook-режим (задай WEBHOOK_URL).")
            return
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
            text="📱 Открыть приложение", web_app=WebAppInfo(url=base_url.rstrip("/") + "/cc"))]])
        await m.answer("📱 <b>Приложение</b>: все команды бота и Claude Code.", reply_markup=kb, parse_mode="HTML")

    dp.message.register(cmd_cc, Command("cc"))
    dp.message.handlers.insert(0, dp.message.handlers.pop())   # поверх общего обработчика текста

    async def _menu() -> None:
        if base_url:
            try:
                await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(
                    text="Команды", web_app=WebAppInfo(url=base_url.rstrip("/") + "/cc")))
            except Exception as e:
                print("Кнопка меню приложения:", e)

    dp.startup.register(_menu)
