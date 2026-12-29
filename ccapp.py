"""Мини-приложение «Claude Code» для Telegram (только Premium и админы).

Подключение в mute_bot.py, внутри run_webhook(), после app = web.Application():

    import ccapp
    ccapp.setup(app, dp, bot, TOKEN, WEBHOOK_BASE, ask_ai, has_full_ai, user_ai_pick, AI_PROVIDERS,
                cc_profile, cc_invoice, cc_trial, cc_models, cc_setmodel, cc_settings, cc_setsettings, cc_admin, cc_adminact)

HTML-файл claude_code_app.html должен лежать рядом с ботом. Нужен webhook-режим (HTTPS-адрес).
Открыть приложение: команда /cc в чате с ботом.
"""
import asyncio
import hashlib
import hmac
import io
import json
import os
import re
import time
import zipfile
from urllib.parse import parse_qsl

from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web
from aiogram.filters import Command
from aiogram.types import (BufferedInputFile, InlineKeyboardButton,
                           InlineKeyboardMarkup, MenuButtonWebApp, Message, WebAppInfo)

HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "claude_code_app.html")
MAX_MSGS, MAX_LEN, AUTH_TTL = 24, 40000, 86400

# ---------- Удалённая среда (отдельный контейнер ccenv, см. папку ccenv/) ----------
# Установка пакетов, запуск тестов и правка файлов выполняются НЕ в процессе бота, а в отдельном сервисе.
# Бот только проверяет Premium и пересылает запросы. CCENV_URL=http://ccenv:8080, CCENV_TOKEN=<тот же секрет>.
ENV_URL, ENV_TOKEN = os.getenv("CCENV_URL", "").rstrip("/"), os.getenv("CCENV_TOKEN", "")
ENV_OPS = {"status", "exec", "install", "job", "cancel", "ls", "read", "write", "rm", "reset"}
_env_http: dict = {}

# ---------- Голосовой режим ----------
LIVE_URL = ("wss://generativelanguage.googleapis.com/ws/"
            "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")
# первая модель основная, вторая — запасная
VOICE_MODELS = [os.getenv("GEMINI_LIVE_MODEL", "gemini-4-live"), "gemini-3.1-flash-live-preview"]
VOICE_NAME = os.getenv("GEMINI_LIVE_VOICE", "Puck")
VOICE_FREE_SEC = 3 * 60                          # лимит одного разговора без Premium
VOICE_FREE_SLOTS = int(os.getenv("VOICE_FREE_SLOTS", "3"))   # одновременных разговоров без Premium
voice_free: set = set()
VOICE_SYSTEM = ("Ты живой дружелюбный собеседник в голосовом разговоре. Говори на языке собеседника, "
                "естественно и коротко, без списков и разметки. Ты ИИ и не выдаёшь себя за человека. "
                "Если просят сделать сайт, бота, скрипт или программу, уточни только суть, если она не названа, "
                "и вызови create_project. "
                "Не говори, что проект готов, пока не придёт системное сообщение об отправке. "
                "Других действий, кроме написания файлов проекта (запускать их ты не можешь), выполнять ты не умеешь и не обещай их.")
SITE_TOOL = {"name": "create_project",
             "description": "Написать сайт, Telegram-бота, скрипт или программу и прислать файлы в чат бота.",
             "parameters": {"type": "OBJECT", "required": ["description"], "properties": {
                 "description": {"type": "STRING", "description": "Что сделать: вид проекта, функции, язык, стиль"}}}}


def project_files(answer: str) -> tuple[dict, str]:
    """Ответ ИИ -> ({имя файла: код}, пояснения без кода)."""
    block = re.compile(r"^```([\w+-]*)[ \t]*\n(.*?)^```[ \t]*$", re.S | re.M)
    ext = {"python": "py", "py": "py", "html": "html", "javascript": "js", "js": "js", "css": "css",
           "json": "json", "bash": "sh", "php": "php"}
    if len(re.findall(r"^```", answer, re.M)) % 2:
        raise ValueError("ответ оборван")
    files = {}
    for n, (lang, code) in enumerate(block.findall(answer), 1):
        m = re.match(r"\s*(?:#|//|<!--|/\*)\s*file:\s*([\w./-]+)", code)
        if not m and lang in ("bash", "sh") and len(code.strip().splitlines()) < 6:
            continue                                  # команды запуска остаются в пояснениях
        default = "index.html" if lang == "html" else f"file{n}.{ext.get(lang, 'txt')}"
        name = "/".join(p for p in (m[1] if m else default).split("/") if p not in ("", ".", ".."))[:80]
        if name in files:
            name = f"{n}_{name}"
        files[name or default] = code
    notes = block.sub(lambda m: m[0] if m[1] in ("bash", "sh") and "file:" not in m[2] else "", answer)
    return files, re.sub(r"\n{3,}", "\n\n", notes).strip()


site_busy: set = set()
site_tasks: set = set()
voice_busy: set = set()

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


def setup(app, dp, bot, token, base_url, ask_ai, has_full_ai, user_ai_pick, providers, profile_fn=None, invoice_fn=None, trial_fn=None,
          models_fn=None, setmodel_fn=None, settings_fn=None, setset_fn=None, admin_fn=None, adminact_fn=None, log_fn=None, voice_fn=None) -> None:
    async def page(_: web.Request) -> web.Response:
        return web.FileResponse(HTML_PATH, headers={"Cache-Control": "no-cache"})

    async def auth(req: web.Request):
        init_data = req.headers.get("X-Init-Data", "")
        if not init_data:                       # клиент шлёт initData в теле запроса (_init)
            try:
                b = await req.json()
                init_data = b.get("_init", "") if isinstance(b, dict) else ""
            except Exception:
                init_data = ""
        u = _user(init_data, token)
        return u["id"] if u else None

    async def env(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        if not (ENV_URL and ENV_TOKEN):
            return web.json_response({"ok": False, "error": "Удалённая среда не подключена (нужны CCENV_URL и CCENV_TOKEN)"})
        if not has_full_ai(uid):
            return web.json_response({"ok": False, "error": "Нужен Premium — команда /premium"}, status=403)
        op = req.match_info["op"]
        if op not in ENV_OPS:
            return web.json_response({"ok": False, "error": "Неизвестная операция"}, status=404)
        try:
            body = await req.json()
        except Exception:
            body = {}
        body = dict(body) if isinstance(body, dict) else {}
        body["uid"] = uid                       # номер берём из подписи Telegram, а не из запроса
        if "ses" not in _env_http:
            _env_http["ses"] = ClientSession(timeout=ClientTimeout(total=40))
        try:
            async with _env_http["ses"].post(f"{ENV_URL}/v1/{op}", json=body, headers={"X-Env-Token": ENV_TOKEN}) as r:
                data = await r.json(content_type=None)
        except (ClientError, asyncio.TimeoutError, ValueError):
            return web.json_response({"ok": False, "error": "Среда недоступна, попробуй позже"})
        return web.json_response(data if isinstance(data, dict) else {"ok": False, "error": "Некорректный ответ среды"})

    async def init(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        pick = user_ai_pick(uid)
        model = pick[1] if pick else "авто"
        return web.json_response({"ok": True, "premium": bool(has_full_ai(uid)), "model": model,
                                  "admin": bool(admin_fn and admin_fn(uid, True) is not None),
                                  "run": {"srv": False, "php": False},
                                  "env": bool(ENV_URL and ENV_TOKEN),
                                  "voice": bool(voice_fn and voice_fn(uid) is not None)})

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
        if log_fn:
            log_fn(uid, "🖥 Claude Code", msgs[-1]["content"])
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

    async def profile(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or profile_fn is None:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        d = await profile_fn(uid)
        d["ok"] = True
        return web.json_response(d)

    async def invoice(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or invoice_fn is None:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        try:
            days = int((await req.json()).get("days"))
            url = await invoice_fn(uid, days)
        except Exception as e:
            return web.json_response({"ok": False, "error": f"Счёт не создан: {e}"[:200]})
        return web.json_response({"ok": bool(url), "url": url, "error": "" if url else "Тариф не найден"})

    async def trial(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or trial_fn is None:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        err = await trial_fn(uid)
        return web.json_response({"ok": not err, "error": err or ""})

    async def models(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or models_fn is None or not has_full_ai(uid):
            return web.json_response({"ok": False, "error": "Нужен Premium"}, status=403)
        d = models_fn(uid)
        d["ok"] = True
        return web.json_response(d)

    async def setmodel(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or setmodel_fn is None:
            return web.json_response({"ok": False, "error": "Нет доступа"}, status=403)
        err = setmodel_fn(uid, str((await req.json()).get("id", "")))
        return web.json_response({"ok": not err, "error": err or ""})

    def _zip_name(raw: str, seen: set) -> str:
        parts = [p for p in raw.replace("\\", "/").split("/") if p not in ("", ".", "..")]
        name = "/".join(parts)[:120] or "file.txt"
        base, dot, ext = name.rpartition(".")
        i, cand = 2, name
        while cand in seen:
            cand = f"{base}_{i}.{ext}" if dot and base else f"{name}_{i}"
            i += 1
        seen.add(cand)
        return cand

    async def zipfiles(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or not has_full_ai(uid):
            return web.json_response({"ok": False, "error": "Нет доступа"}, status=403)
        try:
            items = (await req.json()).get("files", [])
        except Exception:
            items = []
        buf, seen, total = io.BytesIO(), set(), 0
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for it in items[:40] if isinstance(items, list) else []:
                code = str(it.get("code") or "") if isinstance(it, dict) else ""
                if not code.strip():
                    continue
                total += len(code)
                if total > 1_500_000:
                    break
                z.writestr(_zip_name(str(it.get("name") or "file.txt"), seen), code)
        if not seen:
            return web.json_response({"ok": False, "error": "Нет файлов для архива"})
        try:
            await bot.send_document(uid, BufferedInputFile(buf.getvalue(), filename="claude-code-files.zip"),
                                    caption=f"📦 Файлов в архиве: {len(seen)}")
        except Exception as e:
            return web.json_response({"ok": False, "error": f"Не отправилось: {e}"[:200]})
        return web.json_response({"ok": True})

    async def settings(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or settings_fn is None:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        d = settings_fn(uid)
        d["ok"] = True
        return web.json_response(d)

    async def setsettings(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or setset_fn is None:
            return web.json_response({"ok": False, "error": "Открой приложение из Telegram"}, status=401)
        try:
            body = await req.json()
        except Exception:
            body = {}
        err = setset_fn(uid, body if isinstance(body, dict) else {})
        return web.json_response({"ok": not err, "error": err or ""})

    async def admin(req: web.Request) -> web.Response:
        uid = await auth(req)
        d = admin_fn(uid) if uid and admin_fn else None
        if d is None:
            return web.json_response({"ok": False, "error": "Нет доступа"}, status=403)
        d["ok"] = True
        return web.json_response(d)

    async def adminact(req: web.Request) -> web.Response:
        uid = await auth(req)
        if not uid or adminact_fn is None:
            return web.json_response({"ok": False, "error": "Нет доступа"}, status=403)
        try:
            body = await req.json()
        except Exception:
            body = {}
        try:
            return web.json_response(await adminact_fn(uid, body if isinstance(body, dict) else {}))
        except Exception as e:
            return web.json_response({"ok": False, "error": f"Ошибка: {e}"[:200]})

    # ---------- Голосовой разговор: браузер <-> бот <-> Gemini Live ----------
    async def tell(ws, state, event: str, note: str) -> None:
        """Сообщает о сайте экрану и собеседнику, если разговор ещё идёт."""
        try:
            if not ws.closed:
                await ws.send_json({"site": event})
                await state["up"].send_json({"realtimeInput": {"text": f"[Система] {note} Скажи об этом коротко."}})
        except (ClientError, ConnectionError, RuntimeError):
            pass

    async def make_site(uid: int, what: str, ws, state) -> None:
        try:
            if log_fn:
                log_fn(uid, "🎙 Проект голосом", what)
            prompt = ("Сделай готовый к запуску проект по заданию. Каждый файл целиком, отдельным блоком, "
                      "с именем в первой строке. Сайт делай одним index.html. Для бота добавь requirements.txt, "
                      "токены бери из переменных окружения. В конце коротко напиши, как запустить. Задание: " + what)
            answer = await ask_ai([{"role": "user", "content": prompt}], SYSTEM, uid=uid, timeout=180, task="code")
            files, notes = project_files(answer)
            if answer.startswith("⚠️") or not files:
                raise ValueError(answer[:200])
            if len(files) == 1:
                name, code = next(iter(files.items()))
                data, name = code.encode("utf-8"), os.path.basename(name)
            else:
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                    for fname, code in files.items():
                        z.writestr(fname, code)
                data, name = buf.getvalue(), "project.zip"
            await bot.send_document(uid, BufferedInputFile(data, filename=name), caption="✅ Ваш проект готов.")
            if notes:
                await bot.send_message(uid, notes[:4000], parse_mode=None)
            await tell(ws, state, "done", "Файлы проекта отправлены в чат бота.")
        except Exception as e:
            print("Сайт голосом: не получилось", uid, e)
            try:
                await bot.send_message(uid, "⚠️ Не получилось сделать проект. Попробуйте попросить ещё раз.")
            except Exception:
                pass
            await tell(ws, state, "fail", "Проект сделать не получилось.")
        finally:
            site_busy.discard(uid)

    async def run_tools(calls: list, uid: int, ws, state) -> None:
        replies = []
        for c in calls:
            what = str((c.get("args") or {}).get("description") or "")[:2000]
            if c.get("name") != "create_project" or not what:
                result = "Не понял задание, уточни у пользователя."
            elif not has_full_ai(uid):
                result = "Создание проектов доступно только с Premium (команда /premium)."
            elif uid in site_busy:
                result = "Предыдущий проект ещё пишется."
            else:
                site_busy.add(uid)
                task = asyncio.create_task(make_site(uid, what, ws, state))  # переживает конец звонка
                site_tasks.add(task)
                task.add_done_callback(site_tasks.discard)
                await ws.send_json({"site": "start"})
                result = "Начал писать. Файл придёт в чат бота через пару минут, он ещё не готов."
            replies.append({"id": c.get("id"), "name": c.get("name"), "response": {"result": result}})
        await state["up"].send_json({"toolResponse": {"functionResponses": replies}})

    async def voice(req: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25, max_msg_size=1 << 20)
        await ws.prepare(req)

        async def fail(text: str):
            if not ws.closed:
                await ws.send_json({"error": text})
                await ws.close()
            return ws

        try:                                    # первое сообщение — подпись Telegram
            hello = await ws.receive_json(timeout=10)
            u = _user(str(hello.get("_init", "")), token)
        except Exception:
            u = None
        keys = voice_fn(u["id"]) if u and voice_fn else None
        if keys is None:
            return await fail("Открой приложение из Telegram")
        if not keys:
            return await fail("Не задан GEMINI_API_KEY")
        uid = u["id"]
        limit = None if has_full_ai(uid) else VOICE_FREE_SEC
        if uid in voice_busy:
            return await fail("Разговор уже идёт на другом устройстве")
        if limit and len(voice_free) >= VOICE_FREE_SLOTS:
            return await fail("Все линии заняты, попробуй через пару минут. У Premium очереди нет.")
        voice_busy.add(uid)
        if limit:
            voice_free.add(uid)
        try:
            async with ClientSession() as ses:
                up, why = await voice_connect(ses, keys)
                if up is None:
                    print("Голосовой режим: не удалось подключиться:", why)
                    return await fail("Голосовой ИИ сейчас недоступен, попробуй позже")
                await ws.send_json({"ready": True, "limit": limit})
                state = {"up": up}

                async def to_google():
                    async for m in ws:          # из браузера принимаем только звук
                        if m.type == WSMsgType.TEXT:
                            try:
                                await state["up"].send_json({"realtimeInput": {"audio": {
                                    "data": m.data, "mimeType": "audio/pcm;rate=16000"}}})
                            except (ClientError, ConnectionError, RuntimeError):
                                pass            # идёт переподключение

                async def to_browser():
                    handle = None
                    while True:
                        since = time.time()
                        async for m in state["up"]:
                            if m.type not in (WSMsgType.TEXT, WSMsgType.BINARY):
                                continue
                            d = json.loads(m.data)
                            if "toolCall" in d:
                                await run_tools(d["toolCall"].get("functionCalls") or [], uid, ws, state)
                            if "serverContent" in d:
                                await ws.send_json(d["serverContent"])
                            r = d.get("sessionResumptionUpdate") or {}
                            if r.get("resumable") and r.get("newHandle"):
                                handle = r["newHandle"]
                            if "goAway" in d:
                                break
                        # Google закрывает соединение каждые несколько минут: продолжаем тот же разговор
                        await state["up"].close()
                        if not handle or time.time() - since < 10:
                            return
                        new, _ = await voice_connect(ses, keys, handle)
                        if new is None:
                            return
                        state["up"] = new

                tasks = [asyncio.create_task(to_google()), asyncio.create_task(to_browser())]
                try:
                    done, _ = await asyncio.wait(tasks, timeout=limit, return_when=asyncio.FIRST_COMPLETED)
                    if not done:
                        await fail("3 минуты закончились. С Premium можно говорить без лимита.")
                finally:
                    for t in tasks:
                        t.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    await state["up"].close()
                    await ws.close()
        finally:
            voice_busy.discard(uid)
            voice_free.discard(uid)
        return ws

    async def voice_connect(ses, keys, handle=None):
        why = ""
        for model in VOICE_MODELS:
            for key in keys:
                up = None
                try:
                    up = await ses.ws_connect(LIVE_URL, headers={"x-goog-api-key": key},
                                              heartbeat=25, max_msg_size=8 << 20, timeout=15)
                    await up.send_json({"setup": {
                        "model": f"models/{model}",
                        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOICE_NAME}}}},
                        "systemInstruction": {"parts": [{"text": VOICE_SYSTEM}]},
                        "tools": [{"functionDeclarations": [SITE_TOOL]}],
                        "inputAudioTranscription": {}, "outputAudioTranscription": {},
                        "contextWindowCompression": {"slidingWindow": {}},
                        "sessionResumption": {"handle": handle} if handle else {}}})
                    first = await up.receive(timeout=15)
                    if first.type in (WSMsgType.TEXT, WSMsgType.BINARY) and "setupComplete" in json.loads(first.data):
                        return up, ""
                    why = str(first.extra or first.data)[:200]
                except (ClientError, asyncio.TimeoutError, ValueError, OSError) as e:
                    why = type(e).__name__
                if up is not None:
                    await up.close()
        return None, why

    app.router.add_get("/api/cc/voice", voice)
    app.router.add_post("/api/cc/env/{op}", env)
    app.router.add_post("/api/cc/zip", zipfiles)
    app.router.add_post("/api/cc/settings", settings)
    app.router.add_post("/api/cc/setsettings", setsettings)
    app.router.add_post("/api/cc/admin", admin)
    app.router.add_post("/api/cc/adminact", adminact)
    app.router.add_post("/api/cc/models", models)
    app.router.add_post("/api/cc/setmodel", setmodel)
    app.router.add_post("/api/cc/invoice", invoice)
    app.router.add_post("/api/cc/trial", trial)
    app.router.add_post("/api/cc/profile", profile)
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
                    text="Открыть", web_app=WebAppInfo(url=base_url.rstrip("/") + "/cc")))
            except Exception as e:
                print("Кнопка меню приложения:", e)

    dp.startup.register(_menu)

    async def _close_env(_: web.Application) -> None:
        if "ses" in _env_http:
            await _env_http["ses"].close()

    app.on_cleanup.append(_close_env)
