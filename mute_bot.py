"""
Бот для Telegram Business (Автоматизация чатов)

Команды (пишешь их сам в личном диалоге):
  .мут            — замутить собеседника, его новые сообщения удаляются
  .размут         — снять мут
  .спам N текст   — отправить текст N раз (максимум SPAM_MAX)
  .стоп           — остановить спам
  .ии             — ИИ напишет ответ по последней переписке
  .ии указание    — ИИ ответит по указанию («.ии вежливо откажи»)
  .ии (ответом на сообщение) — ИИ ответит именно на это сообщение
  .хелп           — список команд (исчезает через HELP_TTL секунд)

Требования: Python 3.10+, aiogram 3.20+  (pip install -U aiogram)

Запуск:
  BOT_TOKEN=123:ABC AI_API_KEY=sk-... python mute_bot.py

ИИ работает с любым OpenAI-совместимым API. Чтобы сменить провайдера,
задай переменные AI_API_URL и AI_MODEL (например, OpenRouter или Groq).
"""

import asyncio
import json
import os
from collections import defaultdict, deque

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramRetryAfter
from aiogram.types import BusinessConnection, Message
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

# ---------- Настройки ----------
TOKEN = os.getenv("BOT_TOKEN")
DB_FILE = "muted.json"

MUTE_CMDS = {".мут", ".mute"}
UNMUTE_CMDS = {".размут", ".unmute"}
STOP_CMDS = {".стоп", ".stop"}
HELP_CMDS = {".хелп", ".help", ".команды"}

MUTE_TEXT = "🔇 Пользователь замучен"
UNMUTE_TEXT = "🔊 Пользователь размучен"

SPAM_MAX = 50        # максимум сообщений за одну команду
SPAM_DELAY = 0.7     # пауза между сообщениями, сек (меньше — риск флуд-бана)
HELP_TTL = 20        # через сколько секунд удалить список команд

AI_API_URL = os.getenv("AI_API_URL", "https://api.openai.com/v1/chat/completions")
AI_API_KEY = os.getenv("AI_API_KEY")
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")
AI_HISTORY = 20      # сколько последних сообщений диалога даём ИИ как контекст
AI_SYSTEM = (
    "Ты пишешь ответы в личной переписке Telegram от имени владельца аккаунта. "
    "Пиши коротко и естественно, как живой человек, на языке собеседника. "
    "Не упоминай, что ты ИИ. Выдай только текст ответа, без кавычек и пояснений."
)

HELP_TEXT = (
    "📋 Команды\n\n"
    ".мут — замутить собеседника\n"
    ".размут — снять мут\n"
    f".спам N текст — отправить текст N раз (макс. {SPAM_MAX})\n"
    ".стоп — остановить спам\n"
    ".ии — ИИ ответит по переписке\n"
    ".ии указание — ответ по указанию\n"
    ".ии ответом на сообщение — ответ на него\n"
    ".хелп — этот список"
)

bot = Bot(TOKEN)
dp = Dispatcher()

spam_tasks: dict[tuple[str, int], asyncio.Task] = {}
history: dict[tuple[str, int], deque] = defaultdict(lambda: deque(maxlen=AI_HISTORY))
owners: dict[str, int] = {}   # business_connection_id -> id владельца аккаунта


# ---------- Хранилище мутов ----------
def load_db() -> dict:
    try:
        with open(DB_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_db() -> None:
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(muted, f)


muted: dict[str, list[int]] = load_db()   # business_connection_id -> [chat_id, ...]


# ---------- Вспомогательное ----------
async def get_owner_id(conn_id: str) -> int:
    if conn_id not in owners:
        conn = await bot.get_business_connection(conn_id)
        owners[conn_id] = conn.user.id
    return owners[conn_id]


async def delete_msg(conn_id: str, msg_id: int) -> None:
    try:
        await bot.delete_business_messages(
            business_connection_id=conn_id, message_ids=[msg_id]
        )
    except Exception:
        pass


async def set_text(conn_id: str, chat_id: int, msg_id: int, text: str) -> int:
    """Редактирует сообщение; если нельзя — удаляет и шлёт заново.
    Возвращает id сообщения, в котором теперь стоит текст."""
    try:
        await bot.edit_message_text(
            text=text,
            business_connection_id=conn_id,
            chat_id=chat_id,
            message_id=msg_id,
        )
        return msg_id
    except Exception:
        await delete_msg(conn_id, msg_id)
        sent = await bot.send_message(chat_id, text, business_connection_id=conn_id)
        return sent.message_id


async def replace_text(m: Message, text: str) -> int:
    return await set_text(m.business_connection_id, m.chat.id, m.message_id, text)


async def delete_later(conn_id: str, msg_id: int, delay: float) -> None:
    await asyncio.sleep(delay)
    await delete_msg(conn_id, msg_id)


# ---------- Спам ----------
async def spam_worker(conn_id: str, chat_id: int, count: int, text: str) -> None:
    try:
        for _ in range(count):
            try:
                await bot.send_message(chat_id, text, business_connection_id=conn_id)
            except TelegramRetryAfter as e:      # Telegram просит подождать
                await asyncio.sleep(e.retry_after + 1)
                await bot.send_message(chat_id, text, business_connection_id=conn_id)
            await asyncio.sleep(SPAM_DELAY)
    except asyncio.CancelledError:
        pass
    finally:
        spam_tasks.pop((conn_id, chat_id), None)


async def start_spam(m: Message) -> None:
    """Формат: .спам 10 текст сообщения"""
    parts = (m.text or "").split(maxsplit=2)
    await delete_msg(m.business_connection_id, m.message_id)
    if len(parts) < 3 or not parts[1].isdigit():
        return
    count = min(int(parts[1]), SPAM_MAX)
    key = (m.business_connection_id, m.chat.id)
    if key in spam_tasks:              # не запускаем второй спам в том же чате
        return
    spam_tasks[key] = asyncio.create_task(
        spam_worker(m.business_connection_id, m.chat.id, count, parts[2])
    )


# ---------- ИИ ----------
async def ask_ai(prompt: str) -> str:
    if not AI_API_KEY:
        return "⚠️ Не задан AI_API_KEY"
    payload = {
        "model": AI_MODEL,
        "messages": [
            {"role": "system", "content": AI_SYSTEM},
            {"role": "user", "content": prompt},
        ],
    }
    headers = {"Authorization": f"Bearer {AI_API_KEY}"}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(
                AI_API_URL, json=payload, headers=headers,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as r:
                data = await r.json(content_type=None)
        return data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        err = data.get("error") if "data" in locals() and isinstance(data, dict) else e
        return f"⚠️ Ошибка ИИ: {err}"


async def ai_reply(m: Message) -> None:
    conn_id, chat_id = m.business_connection_id, m.chat.id
    parts = (m.text or "").split(maxsplit=1)
    instruction = parts[1] if len(parts) > 1 else ""

    lines = [f"{'Я' if who == 'me' else 'Собеседник'}: {text}"
             for who, text in history[(conn_id, chat_id)]]
    reply_to = m.reply_to_message
    reply_text = (reply_to.text or reply_to.caption) if reply_to else None

    if not lines and not reply_text and not instruction:
        msg_id = await replace_text(m, "⚠️ Пока нечего отвечать — в диалоге нет сообщений")
        asyncio.create_task(delete_later(conn_id, msg_id, 5))
        return

    prompt = ""
    if lines:
        prompt += "Последняя переписка:\n" + "\n".join(lines) + "\n\n"
    if reply_text:
        prompt += f"Ответь именно на это сообщение: {reply_text}\n"
    prompt += (f"Указание: {instruction}" if instruction
               else "Напиши мой следующий ответ собеседнику.")

    msg_id = await replace_text(m, "✍️ ...")
    answer = await ask_ai(prompt)
    await set_text(conn_id, chat_id, msg_id, answer)


# ---------- Обработчики ----------
@dp.business_connection()
async def on_connection(conn: BusinessConnection) -> None:
    owners[conn.id] = conn.user.id


async def handle(m: Message, is_new: bool) -> None:
    conn_id = m.business_connection_id
    chats = muted.setdefault(conn_id, [])
    is_owner = bool(m.from_user) and m.from_user.id == await get_owner_id(conn_id)
    text = (m.text or m.caption or "").strip()

    # Запоминаем переписку для ИИ (команды и удаляемые сообщения не пишем)
    if is_new and text and not text.startswith(".") and (is_owner or m.chat.id not in chats):
        history[(conn_id, m.chat.id)].append(("me" if is_owner else "them", text))

    if is_owner:
        cmd = text.lower()
        if cmd in MUTE_CMDS:
            if m.chat.id not in chats:
                chats.append(m.chat.id)
                save_db()
            await replace_text(m, MUTE_TEXT)
        elif cmd in UNMUTE_CMDS:
            if m.chat.id in chats:
                chats.remove(m.chat.id)
                save_db()
            await replace_text(m, UNMUTE_TEXT)
        elif cmd.startswith(".спам") or cmd.startswith(".spam"):
            await start_spam(m)
        elif cmd in STOP_CMDS:
            task = spam_tasks.pop((conn_id, m.chat.id), None)
            if task:
                task.cancel()
            await delete_msg(conn_id, m.message_id)
        elif cmd in HELP_CMDS:
            msg_id = await replace_text(m, HELP_TEXT)
            asyncio.create_task(delete_later(conn_id, msg_id, HELP_TTL))
        elif cmd == ".ии" or cmd.startswith(".ии ") or cmd == ".ai" or cmd.startswith(".ai "):
            await ai_reply(m)
        return

    # Сообщение от собеседника в замученном чате — удаляем
    if m.chat.id in chats:
        await delete_msg(conn_id, m.message_id)


@dp.business_message()
async def on_message(m: Message) -> None:
    await handle(m, is_new=True)


@dp.edited_business_message()
async def on_edited(m: Message) -> None:
    await handle(m, is_new=False)


# ---------- Запуск ----------
# Если задан WEBHOOK_URL (или бот запущен на Render, где RENDER_EXTERNAL_URL
# задаётся автоматически) — работаем через вебхук. Иначе — обычный polling.
WEBHOOK_BASE = os.getenv("WEBHOOK_URL") or os.getenv("RENDER_EXTERNAL_URL")
WEBHOOK_PATH = "/webhook"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET") or (TOKEN or "x:secret").split(":")[-1]


async def on_startup(bot: Bot) -> None:
    await bot.set_webhook(
        f"{WEBHOOK_BASE.rstrip('/')}{WEBHOOK_PATH}",
        secret_token=WEBHOOK_SECRET,
        allowed_updates=dp.resolve_used_update_types(),
    )


async def health(request: web.Request) -> web.Response:
    return web.Response(text="ok")   # для пингера, чтобы сервис не засыпал


def run_webhook() -> None:
    dp.startup.register(on_startup)
    app = web.Application()
    app.router.add_get("/", health)
    SimpleRequestHandler(
        dispatcher=dp, bot=bot, secret_token=WEBHOOK_SECRET
    ).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    web.run_app(app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")))


async def run_polling() -> None:
    await bot.delete_webhook()
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    if WEBHOOK_BASE:
        run_webhook()
    else:
        asyncio.run(run_polling())
