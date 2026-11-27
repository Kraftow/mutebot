"""
Бот для Telegram Business (Автоматизация чатов) + ИИ-собеседник

Команды в личных диалогах (пишешь их сам):
  .мут            — замутить собеседника (его сообщения удаляются),
                    под сообщением появляется кнопка «Размутить»
  .размут         — снять мут
  .спам N текст   — отправить текст N раз (максимум SPAM_MAX)
  .стоп           — остановить спам
  .ии             — ИИ напишет ответ по последней переписке
  .ии указание    — ИИ ответит по указанию («.ии вежливо откажи»)
  .ии (ответом на сообщение) — ИИ ответит именно на это сообщение
  .хелп           — список команд (исчезает через HELP_TTL секунд)

В чате с самим ботом:
  /start — описание возможностей
  /new   — начать разговор с ИИ заново
  любое сообщение — ответ ИИ

Требования: Python 3.10+, aiogram 3.20+  (pip install -U aiogram)
Переменные окружения: BOT_TOKEN, AI_API_KEY, AI_API_URL, AI_MODEL
"""

import asyncio
import json
import os
import random
from collections import OrderedDict, defaultdict, deque
from html import escape as html_escape

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BusinessConnection,
    BusinessMessagesDeleted,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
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
UNMUTE_BUTTON = "🔊 Размутить"

SPAM_MAX = 50        # максимум сообщений за одну команду
SPAM_DELAY = 0.7     # пауза между сообщениями, сек (меньше — риск флуд-бана)
HELP_TTL = 20        # через сколько секунд удалить список команд
BAN_SECONDS = 15     # длительность отсчёта в .ban
SNOS_SECONDS = 20    # длительность анимации .snos

# Удалённые/изменённые сообщения собеседников присылаются тебе в чат с ботом
SAVE_DELETED = os.getenv("SAVE_DELETED", "1") == "1"
CACHE_SIZE = 5000    # сколько последних сообщений держать в памяти

# .type — эффект печатания
TYPE_FRAMES = 15     # максимум кадров
TYPE_DELAY = 0.4     # пауза между кадрами, сек

# .кубик и другие анимированные эмодзи Telegram
DICE_CMDS = {
    ".кубик": "🎲", ".dice": "🎲",
    ".дартс": "🎯", ".darts": "🎯",
    ".боулинг": "🎳", ".bowling": "🎳",
    ".баскет": "🏀", ".basket": "🏀",
    ".футбол": "⚽", ".football": "⚽",
    ".слоты": "🎰", ".slots": "🎰",
}

# .курс — какие валюты и монеты показывать
FIAT_BASE = os.getenv("FIAT_BASE", "UAH")          # в какой валюте показывать
FIAT_LIST = ["USD", "EUR", "PLN", "GBP"]
CRYPTO_LIST = {                                     # id на CoinGecko -> подпись
    "bitcoin": "BTC", "ethereum": "ETH",
    "the-open-network": "TON", "solana": "SOL",
}

AI_API_URL = os.getenv("AI_API_URL", "https://api.groq.com/openai/v1/chat/completions")
AI_API_KEY = os.getenv("AI_API_KEY")
AI_MODEL = os.getenv("AI_MODEL", "openai/gpt-oss-120b")
AI_HISTORY = 20      # сколько последних сообщений даём ИИ как контекст

# Расшифровка голосовых (.текст) — Whisper через тот же ключ Groq
STT_API_URL = os.getenv("STT_API_URL", "https://api.groq.com/openai/v1/audio/transcriptions")
STT_MODEL = os.getenv("STT_MODEL", "whisper-large-v3-turbo")

# Главные аккаунты (твой Telegram ID, можно несколько через запятую).
# Их нельзя замутить и заспамить через этого бота, а если такой аккаунт
# пишет ".размут" или ".стоп" в чате, где на нём мут/спам, — они снимаются.
# Свой ID можно узнать командой /id в чате с ботом.
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()}
PROTECTED_TEXT = "⛔ Этого пользователя нельзя замутить или заспамить"

# True — с ИИ в чате с ботом может говорить кто угодно (тратит твой лимит API).
# False — только те, кто подключил бота в «Автоматизации чатов».
AI_CHAT_FOR_ALL = os.getenv("AI_CHAT_FOR_ALL", "1") == "1"

AI_SYSTEM_REPLY = (
    "Ты пишешь ответы в личной переписке Telegram от имени владельца аккаунта. "
    "Пиши коротко и естественно, как живой человек, на языке собеседника. "
    "Не упоминай, что ты ИИ. Выдай только текст ответа, без кавычек и пояснений."
)
AI_SYSTEM_CHAT = (
    "Ты дружелюбный и полезный ассистент в Telegram. Отвечай на языке пользователя, "
    "по делу и без лишней воды. Не используй Markdown-разметку и таблицы — "
    "пиши обычным текстом, списки можно делать через дефис."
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
    ".текст ответом на голосовое/кружок — расшифровка в чат с ботом\n"
    ".flip — подбросить монетку\n"
    ".ban — шуточная выдача бана\n"
    ".snos — шуточный «снос» аккаунта\n"
    ".кубик .дартс .боулинг .баскет .футбол .слоты — игры\n"
    ".type текст — эффект печатания\n"
    ".курс — курсы валют и крипты\n"
    ".хелп — этот список"
)

START_TEXT = (
    "👋 Привет! Я помощник для твоих личных чатов и ИИ-собеседник.\n\n"
    "🤖 Как подключить\n"
    "Настройки → Мой профиль → Автоматизация чатов → выбери меня "
    "и разреши удалять сообщения.\n\n"
    "⚙️ Команды в личных диалогах (пишешь сам)\n"
    ".мут — замутить собеседника: его сообщения будут удаляться, "
    "под сообщением появится кнопка «Размутить»\n"
    ".размут — снять мут\n"
    f".спам N текст — отправить текст N раз (макс. {SPAM_MAX})\n"
    ".стоп — остановить спам\n"
    ".ии — ИИ напишет ответ за тебя по переписке\n"
    ".ии указание — например «.ии вежливо откажи»\n"
    ".ии ответом на сообщение — ответ именно на него\n"
    ".текст ответом на голосовое или кружок — расшифровка придёт сюда, "
    "собеседник ничего не увидит\n\n"
    "🎲 Развлечения\n"
    ".flip — подбросить монетку\n"
    ".ban — шуточная выдача бана с обратным отсчётом\n"
    ".snos — шуточный «снос» аккаунта в стиле терминала\n"
    ".кубик, .дартс, .боулинг, .баскет, .футбол, .слоты — анимированные игры\n"
    ".type текст — текст появляется по буквам\n\n"
    "🛠 Полезное\n"
    ".курс — курсы валют и криптовалют\n"
    "🗑 Если собеседник удалит или изменит сообщение — я пришлю тебе сюда оригинал\n\n"
    ".хелп — список команд\n\n"
    "💬 Чат с ИИ\n"
    "Просто напиши мне любое сообщение здесь — я отвечу.\n"
    "/new — начать разговор заново"
)

bot = Bot(TOKEN)
dp = Dispatcher()

spam_tasks: dict[tuple[str, int], asyncio.Task] = {}
history: dict[tuple[str, int], deque] = defaultdict(lambda: deque(maxlen=AI_HISTORY))
chat_history: dict[int, deque] = defaultdict(lambda: deque(maxlen=AI_HISTORY))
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

# Известные пользователи бота — чтобы уведомлять админов только о новых
USERS_FILE = "users.json"


def load_users() -> dict:
    try:
        with open(USERS_FILE, encoding="utf-8") as f:
            data = json.load(f)
            return {k: set(data.get(k, [])) for k in ("chat", "conn", "owners")}
    except (FileNotFoundError, json.JSONDecodeError):
        return {"chat": set(), "conn": set(), "owners": set()}


def save_users() -> None:
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump({k: sorted(v) for k, v in known_users.items()}, f)


known_users: dict[str, set[int]] = load_users()   # chat — писали боту, conn — подключили бота
# owners — все, кто подключал бота (их сообщения в чужих подключениях не сохраняем)


async def notify_new_user(user, kind: str, text: str) -> None:
    """Шлёт админам уведомление о новом пользователе (один раз на человека)."""
    if user is None or user.is_bot or user.id in ADMIN_IDS or user.id in known_users[kind]:
        return
    known_users[kind].add(user.id)
    save_users()
    uname = f"@{user.username}" if user.username else "нет username"
    msg = f"{text}\n\n👤 {user.full_name}\n🔗 {uname}\n🆔 {user.id}"
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, msg)
        except Exception as e:
            print("Не удалось уведомить админа:", e)


# ---------- Вспомогательное ----------
async def get_owner_id(conn_id: str) -> int:
    if conn_id not in owners:
        conn = await bot.get_business_connection(conn_id)
        owners[conn_id] = conn.user.id
    if owners[conn_id] not in known_users["owners"]:
        known_users["owners"].add(owners[conn_id])
        save_users()
    return owners[conn_id]


def unmute_kb(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=UNMUTE_BUTTON, callback_data=f"unmute:{chat_id}")
    ]])


# Сообщения, которые бот сам удалил или изменил, — о них не уведомляем
bot_touched: OrderedDict = OrderedDict()


def mark_touched(conn_id: str, msg_id: int) -> None:
    bot_touched[(conn_id, msg_id)] = True
    while len(bot_touched) > 5000:
        bot_touched.popitem(last=False)


def is_bot_message(m: Message) -> bool:
    """Сообщение отправлено самим ботом (от имени владельца или от себя)."""
    if m.sender_business_bot:
        return True
    return bool(m.from_user) and (m.from_user.is_bot or m.from_user.id == bot.id)


async def delete_msg(conn_id: str, msg_id: int, chat_id: int | None = None) -> None:
    mark_touched(conn_id, msg_id)          # помечаем ДО удаления, чтобы не было гонки
    if chat_id is not None:
        msg_cache.pop((conn_id, chat_id, msg_id), None)
    try:
        await bot.delete_business_messages(
            business_connection_id=conn_id, message_ids=[msg_id]
        )
    except Exception:
        pass


async def set_text(conn_id: str, chat_id: int, msg_id: int, text: str,
                   kb: InlineKeyboardMarkup | None = None,
                   html: bool = False) -> int:
    """Редактирует сообщение; если нельзя — удаляет и шлёт заново.
    Возвращает id сообщения, в котором теперь стоит текст."""
    parse_mode = "HTML" if html else None
    mark_touched(conn_id, msg_id)
    msg_cache.pop((conn_id, chat_id, msg_id), None)
    try:
        await bot.edit_message_text(
            text=text,
            business_connection_id=conn_id,
            chat_id=chat_id,
            message_id=msg_id,
            reply_markup=kb,
            parse_mode=parse_mode,
        )
        return msg_id
    except TelegramRetryAfter as e:
        await asyncio.sleep(e.retry_after + 1)
        return await set_text(conn_id, chat_id, msg_id, text, kb, html)
    except Exception:
        await delete_msg(conn_id, msg_id)
        sent = await bot.send_message(
            chat_id, text, business_connection_id=conn_id,
            reply_markup=kb, parse_mode=parse_mode,
        )
        return sent.message_id


async def replace_text(m: Message, text: str,
                       kb: InlineKeyboardMarkup | None = None,
                       html: bool = False) -> int:
    return await set_text(m.business_connection_id, m.chat.id, m.message_id, text, kb, html)


async def delete_later(conn_id: str, msg_id: int, delay: float) -> None:
    await asyncio.sleep(delay)
    await delete_msg(conn_id, msg_id)


def split_text(text: str, size: int = 4000) -> list[str]:
    return [text[i:i + size] for i in range(0, len(text), size)] or ["…"]


# ---------- Мут ----------
def set_muted(conn_id: str, chat_id: int, value: bool) -> None:
    chats = muted.setdefault(conn_id, [])
    if value and chat_id not in chats:
        chats.append(chat_id)
        save_db()
    elif not value and chat_id in chats:
        chats.remove(chat_id)
        save_db()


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
    await delete_msg(m.business_connection_id, m.message_id, m.chat.id)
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
async def ask_ai(messages: list[dict], system: str) -> str:
    if not AI_API_KEY:
        return "⚠️ Не задан AI_API_KEY"
    payload = {
        "model": AI_MODEL,
        "messages": [{"role": "system", "content": system}, *messages],
    }
    headers = {"Authorization": f"Bearer {AI_API_KEY}"}
    data = None
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(
                AI_API_URL, json=payload, headers=headers,
                timeout=aiohttp.ClientTimeout(total=90),
            ) as r:
                data = await r.json(content_type=None)
        return (data["choices"][0]["message"]["content"] or "").strip() or "…"
    except Exception as e:
        err = data.get("error") if isinstance(data, dict) and data.get("error") else e
        return f"⚠️ Ошибка ИИ: {err}"


async def ai_reply(m: Message) -> None:
    """Команда .ии в личном диалоге — ответ от имени владельца."""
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
    answer = await ask_ai([{"role": "user", "content": prompt}], AI_SYSTEM_REPLY)
    await set_text(conn_id, chat_id, msg_id, answer[:4000])


# ---------- Расшифровка голосовых (.текст) ----------
async def transcribe(file_id: str, filename: str) -> str:
    if not AI_API_KEY:
        return "⚠️ Не задан AI_API_KEY"
    data = None
    try:
        file = await bot.get_file(file_id)
        buf = await bot.download_file(file.file_path)
        form = aiohttp.FormData()
        form.add_field("file", buf.getvalue(), filename=filename)
        form.add_field("model", STT_MODEL)
        async with aiohttp.ClientSession() as s:
            async with s.post(
                STT_API_URL, data=form,
                headers={"Authorization": f"Bearer {AI_API_KEY}"},
                timeout=aiohttp.ClientTimeout(total=120),
            ) as r:
                data = await r.json(content_type=None)
        return (data.get("text") or "").strip() or "🤷 Речь не распознана"
    except Exception as e:
        err = data.get("error") if isinstance(data, dict) and data.get("error") else e
        return f"⚠️ Ошибка расшифровки: {err}"


async def text_cmd(m: Message) -> None:
    """.текст ответом на голосовое/кружок — расшифровка уходит владельцу в чат с ботом."""
    conn_id = m.business_connection_id
    await delete_msg(conn_id, m.message_id, m.chat.id)   # собеседник ничего не увидит
    owner_id = await get_owner_id(conn_id)
    r = m.reply_to_message
    media = None
    if r:
        if r.voice:
            media = (r.voice.file_id, "voice.ogg")
        elif r.video_note:
            media = (r.video_note.file_id, "video.mp4")
        elif r.audio:
            media = (r.audio.file_id, r.audio.file_name or "audio.mp3")
        elif r.video:
            media = (r.video.file_id, "video.mp4")
    try:
        if not media:
            await bot.send_message(owner_id, "⚠️ Напиши .текст ответом на голосовое или кружок")
            return
        text = await transcribe(*media)
        who = m.chat.full_name or "собеседника"
        for part in split_text(f"📝 Расшифровка ({who}):\n\n{text}"):
            await bot.send_message(owner_id, part)
    except Exception as e:
        # Бот не может написать, если владелец ни разу не нажал /start в чате с ним
        print("Не удалось отправить расшифровку владельцу:", e)


# ---------- Развлечения (.flip, .ban, .snos) ----------
async def animate(m: Message, frames: list[str], delay: float = 1.0) -> int:
    """Проигрывает кадры в сообщении. Возвращает id итогового сообщения."""
    conn_id, chat_id = m.business_connection_id, m.chat.id
    msg_id = await replace_text(m, frames[0], html=True)
    for frame in frames[1:]:
        await asyncio.sleep(delay)
        msg_id = await set_text(conn_id, chat_id, msg_id, frame, html=True)
    return msg_id


def result_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=RESULT_BUTTON, callback_data="joke")
    ]])


async def show_joke(m: Message, msg_id: int) -> None:
    """После загрузки добавляет кнопку «Посмотреть результат».
    Нажатие показывает только всплывающее окно, сообщение не меняется."""
    conn_id, chat_id = m.business_connection_id, m.chat.id
    await asyncio.sleep(JOKE_PAUSE)
    mark_touched(conn_id, msg_id)   # правка кнопки — это тоже действие бота
    try:
        await bot.edit_message_reply_markup(
            business_connection_id=conn_id, chat_id=chat_id,
            message_id=msg_id, reply_markup=result_kb(),
        )
    except Exception:
        pass


JOKE_PAUSE = 1.5     # пауза после загрузки до появления кнопки, сек
RESULT_BUTTON = "📄 Посмотреть результат"
JOKE_POPUP = "Ваш аккаунт заморожен!❌\n\nТвой аккаунт удален навсегда!"   # до 200 символов


def target_name(m: Message) -> str:
    name = f"@{m.chat.username}" if m.chat.username else (m.chat.full_name or "пользователь")
    return html_escape(name)


async def flip_cmd(m: Message) -> None:
    result = random.choice(["🦅 Орёл!", "🪙 Решка!"])
    await animate(m, [
        "🪙 Подбрасываю монетку...",
        "🪙 Монетка в воздухе...",
        "🪙 Падает...",
        f"Выпало: <b>{result}</b>",
    ], delay=0.8)


async def ban_cmd(m: Message) -> None:
    name = target_name(m)
    # Обратный отсчёт BAN_SECONDS секунд, кадр каждую секунду
    frames = [f"🔨 Выдача бана {name}...\n⏳ Бан через <b>{s}</b> сек."
              for s in range(BAN_SECONDS, 0, -1)]
    frames.append(f"⛔ <b>{name} забанен навсегда!</b>")
    msg_id = await animate(m, frames, delay=1.0)
    await show_joke(m, msg_id)


async def snos_cmd(m: Message) -> None:
    name = target_name(m)

    def term(lines: list[str]) -> str:
        return "<pre>" + "\n".join(lines) + "</pre>"

    bar = lambda p: "▓" * (p // 10) + "░" * (10 - p // 10) + f" {p}%"
    head = [
        f"$ snos --target {name}",
        "[*] Подключение к серверу... OK",
        "[*] Поиск аккаунта... найден",
        "[*] Получение данных... OK",
    ]
    steps = [head[:1] + ["[*] Подключение к серверу..."]]
    steps.append(head[:2] + ["[*] Поиск аккаунта..."])
    steps.append(head[:3] + ["[*] Получение данных..."])
    for p in range(0, 101, 10):                       # 11 кадров прогресса
        steps.append(head + ["[*] Снос " + bar(p)])
    steps.append(head + ["[*] Снос " + bar(100), "[✓] Аккаунт снесён"])

    frames = [term(s) for s in steps]
    # растягиваем анимацию ровно на SNOS_SECONDS
    msg_id = await animate(m, frames, delay=SNOS_SECONDS / (len(frames) - 1))
    await show_joke(m, msg_id)


# ---------- Удалённые и изменённые сообщения ----------
msg_cache: OrderedDict = OrderedDict()   # (conn_id, chat_id, msg_id) -> данные


def extract_media(m: Message) -> tuple[str | None, str | None]:
    if m.photo:
        return "photo", m.photo[-1].file_id
    for kind in ("video", "voice", "video_note", "audio", "document", "animation", "sticker"):
        obj = getattr(m, kind, None)
        if obj:
            return kind, obj.file_id
    return None, None


def cache_message(m: Message) -> None:
    if not SAVE_DELETED:
        return
    kind, file_id = extract_media(m)
    text = m.text or m.caption or ""
    if not text and not kind:
        return
    msg_cache[(m.business_connection_id, m.chat.id, m.message_id)] = {
        "name": m.from_user.full_name if m.from_user else "Собеседник",
        "text": text, "kind": kind, "file_id": file_id,
    }
    while len(msg_cache) > CACHE_SIZE:
        msg_cache.popitem(last=False)


async def send_media(chat_id: int, kind: str, file_id: str, caption: str) -> None:
    senders = {
        "photo": bot.send_photo, "video": bot.send_video, "voice": bot.send_voice,
        "audio": bot.send_audio, "document": bot.send_document,
        "animation": bot.send_animation,
    }
    if kind in senders:
        await senders[kind](chat_id, file_id, caption=caption[:1024])
        return
    # Кружки и стикеры не поддерживают подпись — шлём текст отдельно
    await bot.send_message(chat_id, caption[:4000])
    if kind == "video_note":
        await bot.send_video_note(chat_id, file_id)
    elif kind == "sticker":
        await bot.send_sticker(chat_id, file_id)


async def notify_edit(m: Message) -> None:
    key = (m.business_connection_id, m.chat.id, m.message_id)
    saved = msg_cache.get(key)
    new_text = m.text or m.caption or ""
    if not SAVE_DELETED or not saved:
        return
    if (m.business_connection_id, m.message_id) in bot_touched:
        saved["text"] = new_text   # изменил бот — молча обновляем
        return
    if saved["text"] == new_text:
        return
    old_text = saved["text"]
    saved["text"] = new_text
    try:
        owner_id = await get_owner_id(m.business_connection_id)
        msg = (f"✏️ {saved['name']} изменил(а) сообщение\n\n"
               f"Было:\n{old_text or '—'}\n\nСтало:\n{new_text or '—'}")
        for part in split_text(msg):
            await bot.send_message(owner_id, part)
    except Exception as e:
        print("Не удалось отправить изменение владельцу:", e)


# ---------- Эффект печатания (.type) ----------
async def type_cmd(m: Message) -> None:
    text = (m.text or "").split(maxsplit=1)[1]
    step = max(1, len(text) // TYPE_FRAMES)        # не больше ~TYPE_FRAMES кадров
    frames = [html_escape(text[:i]) + "▌" for i in range(step, len(text), step)]
    frames.append(html_escape(text))
    await animate(m, frames, delay=TYPE_DELAY)


# ---------- Курсы валют и крипты (.курс) ----------
async def fetch_json(url: str) -> dict:
    async with aiohttp.ClientSession() as s:
        async with s.get(url, timeout=aiohttp.ClientTimeout(total=15)) as r:
            return await r.json(content_type=None)


def fmt(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ")


async def rates_cmd(m: Message) -> None:
    msg_id = await replace_text(m, "💱 Загружаю курсы...")
    lines = ["💱 <b>Курсы</b>\n"]
    try:
        fx = (await fetch_json("https://open.er-api.com/v6/latest/USD"))["rates"]
        base = fx[FIAT_BASE]
        for cur in FIAT_LIST:
            if cur in fx and cur != FIAT_BASE:
                lines.append(f"{cur} → {FIAT_BASE}: <b>{fmt(base / fx[cur])}</b>")
    except Exception:
        lines.append("⚠️ Валюты недоступны")
    lines.append("")
    try:
        ids = ",".join(CRYPTO_LIST)
        cg = await fetch_json(
            f"https://api.coingecko.com/api/v3/simple/price?ids={ids}"
            "&vs_currencies=usd&include_24hr_change=true"
        )
        for cid, label in CRYPTO_LIST.items():
            if cid in cg:
                price = cg[cid]["usd"]
                ch = cg[cid].get("usd_24h_change") or 0
                arrow = "🟢" if ch >= 0 else "🔴"
                lines.append(f"{label}: <b>${fmt(price)}</b> {arrow} {ch:+.1f}%")
    except Exception:
        lines.append("⚠️ Крипта недоступна")
    await set_text(m.business_connection_id, m.chat.id, msg_id, "\n".join(lines), html=True)


# ---------- Бизнес-обработчики ----------
@dp.business_connection()
async def on_connection(conn: BusinessConnection) -> None:
    owners[conn.id] = conn.user.id
    known_users["owners"].add(conn.user.id)
    save_users()
    if conn.is_enabled:
        await notify_new_user(conn.user, "conn", "🔌 Новый пользователь подключил бота в «Автоматизации чатов»")


async def handle(m: Message, is_new: bool) -> None:
    conn_id = m.business_connection_id
    chats = muted.setdefault(conn_id, [])
    is_owner = bool(m.from_user) and m.from_user.id == await get_owner_id(conn_id)
    text = (m.text or m.caption or "").strip()

    # Сообщения, которые отправил сам бот (спам, ответы ИИ, анимации):
    # не сохраняем, не уведомляем и не выполняем как команды
    if is_bot_message(m) or (not is_new and (conn_id, m.message_id) in bot_touched):
        if is_bot_message(m) and is_new and text and not text.startswith("."):
            history[(conn_id, m.chat.id)].append(("me", text))
        return

    # Запоминаем переписку для ИИ (команды и удаляемые сообщения не пишем)
    if is_new and text and not text.startswith(".") and (is_owner or m.chat.id not in chats):
        history[(conn_id, m.chat.id)].append(("me" if is_owner else "them", text))

    # Сохранение сообщений собеседника (чтобы показать удалённые/изменённые)
    # Не сохраняем сообщения тех, кто сам подключал бота: если двое с ботом
    # переписываются, их анимации и команды видны в чужом подключении как
    # «изменённые/удалённые» сообщения собеседника
    if (not is_owner and m.chat.id not in chats
            and m.from_user and m.from_user.id not in known_users["owners"]
            and m.from_user.id not in owners.values()):
        if is_new:
            cache_message(m)
        else:
            await notify_edit(m)

    if is_owner:
        cmd = text.lower()
        # Главный аккаунт нельзя замутить или заспамить
        if m.chat.id in ADMIN_IDS and (
            cmd in MUTE_CMDS or cmd.startswith(".спам") or cmd.startswith(".spam")
        ):
            msg_id = await replace_text(m, PROTECTED_TEXT)
            asyncio.create_task(delete_later(conn_id, msg_id, 5))
            return
        if cmd in MUTE_CMDS:
            set_muted(conn_id, m.chat.id, True)
            await replace_text(m, MUTE_TEXT, unmute_kb(m.chat.id))
        elif cmd in UNMUTE_CMDS:
            set_muted(conn_id, m.chat.id, False)
            await replace_text(m, UNMUTE_TEXT)
        elif cmd.startswith(".спам") or cmd.startswith(".spam"):
            await start_spam(m)
        elif cmd in STOP_CMDS:
            task = spam_tasks.pop((conn_id, m.chat.id), None)
            if task:
                task.cancel()
            await delete_msg(conn_id, m.message_id, m.chat.id)
        elif cmd in HELP_CMDS:
            msg_id = await replace_text(m, HELP_TEXT)
            asyncio.create_task(delete_later(conn_id, msg_id, HELP_TTL))
        elif cmd == ".ии" or cmd.startswith(".ии ") or cmd == ".ai" or cmd.startswith(".ai "):
            await ai_reply(m)
        elif cmd in {".текст", ".text"}:
            await text_cmd(m)
        elif cmd in {".flip", ".монетка"}:
            asyncio.create_task(flip_cmd(m))
        elif cmd in {".ban", ".бан"}:
            asyncio.create_task(ban_cmd(m))
        elif cmd in {".snos", ".снос"}:
            asyncio.create_task(snos_cmd(m))
        elif cmd in DICE_CMDS:
            await delete_msg(conn_id, m.message_id, m.chat.id)
            await bot.send_dice(m.chat.id, emoji=DICE_CMDS[cmd],
                                business_connection_id=conn_id)
        elif cmd.startswith(".type ") or cmd.startswith(".печать "):
            asyncio.create_task(type_cmd(m))
        elif cmd in {".курс", ".kurs", ".rates"}:
            asyncio.create_task(rates_cmd(m))
        return

    # Собеседник — главный аккаунт: его не удаляем, он может снять мут и спам
    if m.from_user and m.from_user.id in ADMIN_IDS:
        cmd = text.lower()
        if cmd in UNMUTE_CMDS or cmd in STOP_CMDS:
            await delete_msg(conn_id, m.message_id, m.chat.id)
            task = spam_tasks.pop((conn_id, m.chat.id), None)
            if task:
                task.cancel()
            if m.chat.id in chats:
                set_muted(conn_id, m.chat.id, False)
                await bot.send_message(m.chat.id, UNMUTE_TEXT, business_connection_id=conn_id)
        elif m.chat.id in chats:
            set_muted(conn_id, m.chat.id, False)   # на всякий случай снимаем мут
        return

    # Сообщение от собеседника в замученном чате — удаляем
    if m.chat.id in chats:
        await delete_msg(conn_id, m.message_id, m.chat.id)


@dp.business_message()
async def on_business_message(m: Message) -> None:
    await handle(m, is_new=True)


@dp.edited_business_message()
async def on_business_edited(m: Message) -> None:
    await handle(m, is_new=False)


@dp.deleted_business_messages()
async def on_business_deleted(event: BusinessMessagesDeleted) -> None:
    if not SAVE_DELETED:
        return
    conn_id = event.business_connection_id
    owner_id = await get_owner_id(conn_id)
    for msg_id in event.message_ids:
        saved = msg_cache.pop((conn_id, event.chat.id, msg_id), None)
        if not saved or (conn_id, msg_id) in bot_touched:   # удалил сам бот
            continue
        head = f"🗑 {saved['name']} удалил(а) сообщение"
        try:
            if saved["kind"]:
                caption = head + (f":\n\n{saved['text']}" if saved["text"] else "")
                await send_media(owner_id, saved["kind"], saved["file_id"], caption)
            elif saved["text"]:
                for part in split_text(f"{head}:\n\n{saved['text']}"):
                    await bot.send_message(owner_id, part)
        except Exception as e:
            print("Не удалось отправить удалённое сообщение владельцу:", e)


# ---------- Кнопка «Посмотреть результат» ----------
@dp.callback_query(F.data == "joke")
async def on_joke_button(cq: CallbackQuery) -> None:
    # Только всплывающее окно Telegram, само сообщение не меняется
    await cq.answer(JOKE_POPUP, show_alert=True)


# ---------- Кнопка «Размутить» ----------
@dp.callback_query(F.data.startswith("unmute:"))
async def on_unmute_button(cq: CallbackQuery) -> None:
    chat_id = int(cq.data.split(":", 1)[1])
    msg = cq.message
    conn_id = getattr(msg, "business_connection_id", None) if msg else None
    if not conn_id:   # запасной вариант: ищем подключение по нажавшему
        conn_id = next((c for c, uid in owners.items() if uid == cq.from_user.id), None)

    is_admin = cq.from_user.id in ADMIN_IDS
    if not conn_id or (not is_admin and cq.from_user.id != await get_owner_id(conn_id)):
        await cq.answer("Размутить может только владелец чата", show_alert=True)
        return

    set_muted(conn_id, chat_id, False)
    if msg:
        await set_text(conn_id, chat_id, msg.message_id, UNMUTE_TEXT)
    await cq.answer("Пользователь размучен")


# ---------- Чат с самим ботом ----------
@dp.message.outer_middleware()
async def new_user_middleware(handler, event: Message, data: dict):
    if event.chat.type == "private":
        asyncio.create_task(notify_new_user(event.from_user, "chat", "🆕 Новый пользователь бота"))
    return await handler(event, data)


@dp.message(CommandStart(), F.chat.type == "private")
async def on_start(m: Message) -> None:
    await m.answer(START_TEXT)


@dp.message(Command("id"), F.chat.type == "private")
async def on_id(m: Message) -> None:
    await m.answer(f"Твой Telegram ID: {m.from_user.id}")


@dp.message(Command("new"), F.chat.type == "private")
async def on_new(m: Message) -> None:
    chat_history.pop(m.chat.id, None)
    await m.answer("🧹 Начали заново. О чём поговорим?")


@dp.message(F.chat.type == "private", F.text)
async def on_private_text(m: Message) -> None:
    if (not AI_CHAT_FOR_ALL and m.from_user.id not in owners.values()
            and m.from_user.id not in ADMIN_IDS):
        await m.answer("Чат с ИИ доступен только тем, кто подключил бота "
                       "в «Автоматизации чатов».")
        return

    hist = chat_history[m.chat.id]
    hist.append({"role": "user", "content": m.text})
    await bot.send_chat_action(m.chat.id, ChatAction.TYPING)
    answer = await ask_ai(list(hist), AI_SYSTEM_CHAT)
    if not answer.startswith("⚠️"):
        hist.append({"role": "assistant", "content": answer})
    else:
        hist.pop()   # не засоряем историю неудачным запросом
    for part in split_text(answer):
        await m.answer(part)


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
