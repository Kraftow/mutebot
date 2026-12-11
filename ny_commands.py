"""Новогодние команды для бизнес-чатов (владелец пишет их сам, как .мут и .ии)."""
import asyncio
import io
import random
from html import escape

from aiogram.types import BufferedInputFile

from ny_config import C, now, next_new_year

SP = "\u3000"                      # ширина примерно как у эмодзи
ALIASES = {
    ".ёлка": "tree", ".елка": "tree", ".tree": "tree",
    ".отсчёт": "count", ".отсчет": "count", ".countdown": "count",
    ".гирлянда": "garland", ".garland": "garland",
    ".снегопад": "snow", ".снег": "snow", ".snow": "snow",
    ".желание": "wish", ".wish": "wish",
    ".поздравь": "greet", ".greet": "greet",
    ".открытка": "card", ".card": "card",
    ".санта": "santa", ".santa": "santa",
    ".нг": "help", ".newyear": "help",
}


def is_cmd(first: str) -> bool:
    return first in ALIASES


def _args(m) -> str:
    parts = (m.text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


class Msg:
    """Обёртка: редактируем одно сообщение (id может поменяться, если Telegram не дал править)."""
    def __init__(self, m):
        self.conn, self.chat, self.id = m.business_connection_id, m.chat.id, m.message_id

    async def put(self, text: str, html: bool = False) -> None:
        self.id = await C.set_text(self.conn, self.chat, self.id, text, None, html)

    async def done_delete(self, delay: float) -> None:
        asyncio.create_task(C.delete_later(self.conn, self.id, delay))


# ---------- .ёлка ----------
def _tree(rows: int, lit: int, star: bool = True) -> str:
    bulbs = ["🔴", "🟡", "🔵", "🟣"]
    out = [(SP * 4 + "⭐") if star else ""]
    for r in range(rows):
        w = 1 + 2 * r
        cells = []
        for c in range(w):
            cells.append(random.choice(bulbs) if lit and random.random() < 0.28 else "🟢")
        out.append(SP * (4 - r) + "".join(cells))
    out.append(SP * 4 + "🟫")
    return "\n".join(x for x in out if x != "")


async def tree(m, _):
    box = Msg(m)
    for rows in range(1, 5):
        await box.put(_tree(rows, 0, star=False))
        await asyncio.sleep(0.8)
    for _i in range(5):
        await box.put(_tree(4, 1))
        await asyncio.sleep(0.8)
    await box.put(_tree(4, 1) + "\n\n🎄 С Новым годом!")


# ---------- .отсчёт ----------
def _count_text() -> str:
    t = next_new_year()
    if t is None:
        return "🎆 Новый год уже наступил! С праздником! 🥂"
    s = max(0, int((t - now()).total_seconds()))
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    mi, sec = divmod(rem, 60)
    return (f"⏳ До Нового года {t.year}:\n\n"
            f"🗓 {d} дн.  🕐 {h} ч.  🕑 {mi} мин.  ⏱ {sec} сек.")


async def count(m, _):
    box = Msg(m)
    live = _args(m).lower() in ("live", "лайв", "живой")
    await box.put(_count_text())
    if live and next_new_year() is not None:
        for _i in range(12):               # ~3 минуты, потом оставляем последний вариант
            await asyncio.sleep(15)
            await box.put(_count_text())


# ---------- .гирлянда ----------
async def garland(m, _):
    box = Msg(m)
    cols = ["🔴", "🟡", "🟢", "🔵", "🟣"]
    for i in range(10):
        line = "".join(cols[(j + i) % len(cols)] for j in range(10))
        await box.put(f"{line}\n   ✨ С наступающим! ✨\n{line[::-1]}")
        await asyncio.sleep(0.8)


# ---------- .снегопад ----------
async def snow(m, _):
    box = Msg(m)
    for _i in range(8):
        rows = []
        for _r in range(5):
            rows.append("".join(("❄️" if random.random() < 0.3 else SP) for _ in range(8)))
        await box.put("\n".join(rows))
        await asyncio.sleep(0.9)
    await box.put("❄️ Пусть в новом году всё будет тихо, тепло и по плану ❄️")


# ---------- ИИ-команды ----------
SYS_WISH = ("Ты весёлый новогодний предсказатель. Человек загадал желание на Новый год. "
            "Ответь по-русски в 2-3 коротких предложениях: тёплое предсказание с лёгким юмором. "
            "Без заголовков и списков, не больше 350 символов.")
SYS_GREET = ("Ты помогаешь написать новогоднее поздравление от первого лица. Учти, кому оно и в каком тоне "
             "(если не сказано — тепло и коротко). Верни только текст поздравления на языке запроса, "
             "без пояснений и кавычек, не больше 600 символов, можно 1-3 эмодзи.")


async def _ai(m, system: str, prompt: str) -> str:
    owner = await C.get_owner_id(m.business_connection_id)
    return (await C.ask_ai([{"role": "user", "content": prompt}], system, uid=owner)).strip()


async def wish(m, _):
    box = Msg(m)
    text = _args(m)
    if not text:
        await box.put("🔮 Напиши желание: .желание хочу в отпуск")
        await box.done_delete(6)
        return
    await box.put("🔮 Звёзды думают…")
    ans = await _ai(m, SYS_WISH, f"Желание: {text}")
    if ans.startswith("⚠️"):
        await box.put(ans[:300])
        await box.done_delete(8)
        return
    await box.put(f"✨ <b>Желание:</b> {escape(text[:200])}\n\n🔮 {escape(ans[:600])}", html=True)


async def greet(m, _):
    box = Msg(m)
    task = _args(m)
    reply = m.reply_to_message
    if not task and not reply:
        await box.put("🎅 Кого поздравить? Например: .поздравь Машу, коротко и смешно")
        await box.done_delete(6)
        return
    ctx = f"\nСообщение собеседника: {reply.text or reply.caption}" if reply and (reply.text or reply.caption) else ""
    await box.put("✍️ Пишу поздравление…")
    ans = await _ai(m, SYS_GREET, f"Задача: {task or 'поздравь собеседника'}{ctx}")
    await box.put(ans[:4000])


# ---------- .открытка ----------
def _wrap(draw, text, font, width):
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if draw.textlength(t, font=font) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _card_png(text: str, year: int) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1080, 1350
    im = Image.new("RGB", (W, H))
    px = ImageDraw.Draw(im)
    for y in range(H):                                   # градиент неба
        k = y / H
        px.line([(0, y), (W, y)], fill=(int(12 + 20 * k), int(22 + 50 * k), int(56 + 60 * k)))
    rnd = random.Random(text)
    for _ in range(140):                                 # снег
        x, y, r = rnd.randrange(W), rnd.randrange(H), rnd.choice((2, 2, 3, 4, 5))
        px.ellipse([x - r, y - r, x + r, y + r], fill=(235, 242, 255))
    px.ellipse([-200, H - 170, W + 200, H + 260], fill=(236, 243, 252))   # сугроб
    cx, base = W // 2, H - 150
    px.rectangle([cx - 28, base - 80, cx + 28, base + 50], fill=(110, 70, 40))
    for i, (w, top) in enumerate(((330, base - 330), (270, base - 520), (200, base - 690))):
        px.polygon([(cx, top), (cx - w // 2, top + 260 - i * 20), (cx + w // 2, top + 260 - i * 20)], fill=(28, 120, 70))
    sx, sy = cx, base - 735                              # звезда
    px.polygon([(sx, sy - 40), (sx + 14, sy - 12), (sx + 44, sy - 10), (sx + 21, sy + 10), (sx + 28, sy + 40),
                (sx, sy + 22), (sx - 28, sy + 40), (sx - 21, sy + 10), (sx - 44, sy - 10), (sx - 14, sy - 12)],
               fill=(255, 205, 70))
    for _ in range(16):                                  # шарики
        y = rnd.randrange(base - 650, base - 90)
        half = 40 + (y - (base - 700)) * 0.28
        x = cx + rnd.randrange(-int(half), int(half) + 1) * 0.8
        px.ellipse([x - 11, y - 11, x + 11, y + 11], fill=rnd.choice(((230, 60, 70), (255, 205, 70), (90, 150, 255))))
    fb, fr = C.ui_font_path(True), C.ui_font_path(False)
    big = ImageFont.truetype(fb, 92)
    mid = ImageFont.truetype(fr or fb, 48)
    small = ImageFont.truetype(fb, 64)
    px.text((W // 2, 150), "С Новым годом!", font=big, fill=(255, 224, 140), anchor="mm")
    y = 270
    for line in _wrap(px, text, mid, W - 200)[:7]:
        px.text((W // 2, y), line, font=mid, fill=(240, 246, 255), anchor="mm")
        y += 66
    px.text((W // 2, H - 60), str(year), font=small, fill=(60, 80, 120), anchor="mm")
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


async def card(m, _):
    box = Msg(m)
    text = _args(m)
    if not C.gfx_ready():
        await box.put("⚠️ Для открыток нужен Pillow и шрифт с кириллицей (ui_font.ttf)")
        await box.done_delete(8)
        return
    low = text.lower()
    if low == "ии" or low.startswith("ии "):
        await box.put("✍️ Придумываю текст…")
        ans = await _ai(m, SYS_GREET.replace("600", "220"), f"Задача: {text[2:].strip() or 'короткое поздравление'}")
        if ans.startswith("⚠️"):
            await box.put(ans[:300])
            await box.done_delete(8)
            return
        text = ans
    text = (text or "Пусть новый год принесёт тепло, удачу и приятные сюрпризы!")[:260]
    year = now().year + (1 if now().month == 12 else 0)
    try:
        png = await asyncio.to_thread(_card_png, text, year)
    except Exception as e:
        await box.put(f"⚠️ Не получилось нарисовать открытку: {e}"[:200])
        await box.done_delete(8)
        return
    await C.bot.send_photo(m.chat.id, BufferedInputFile(png, "ny_card.png"), business_connection_id=m.business_connection_id)
    await C.delete_msg(m.business_connection_id, box.id, m.chat.id)


# ---------- .санта ----------
async def santa(m, _):
    box = Msg(m)
    names = [x.strip() for x in _args(m).replace("\n", ",").split(",") if x.strip()]
    if len(names) < 3 or len(set(n.lower() for n in names)) != len(names):
        await box.put("🎅 Нужно минимум 3 разных имени через запятую: .санта Аня, Борис, Вика")
        await box.done_delete(7)
        return
    for _ in range(200):
        dest = names[:]
        random.shuffle(dest)
        if all(a != b for a, b in zip(names, dest)):
            break
    lines = [f"🎁 <b>{escape(a)}</b> дарит подарок → <b>{escape(b)}</b>" for a, b in zip(names, dest)]
    owner = await C.get_owner_id(m.business_connection_id)
    try:
        await C.bot.send_message(owner, "🎅 <b>Тайный Санта</b>\nЖеребьёвка готова (никому не показывай):\n\n" + "\n".join(lines),
                                 parse_mode="HTML")
        await box.put("🎅 Жеребьёвка проведена — результат отправил тебе в чат с ботом")
    except Exception:
        await box.put("⚠️ Не смог написать тебе в личку: открой чат с ботом и нажми /start")
    await box.done_delete(8)


# ---------- .нг ----------
HELP = (
    "🎄 <b>Новогодние команды</b>\n\n"
    "<b>.ёлка</b> — наряжаем ёлку\n"
    "<b>.отсчёт</b> [live] — сколько до Нового года\n"
    "<b>.гирлянда</b> — мигающая гирлянда\n"
    "<b>.снегопад</b> — снег из эмодзи\n"
    "<b>.желание</b> текст — предсказание от ИИ\n"
    "<b>.поздравь</b> кому и как — поздравление от ИИ\n"
    "<b>.открытка</b> [ии] текст — открытка картинкой\n"
    "<b>.санта</b> имена через запятую — Тайный Санта\n"
    "<b>.стилизация</b> зима / санта / шар — на фото"
)


async def help_(m, _):
    box = Msg(m)
    await box.put(HELP, html=True)
    await box.done_delete(max(C.help_ttl, 25))


HANDLERS = {"tree": tree, "count": count, "garland": garland, "snow": snow, "wish": wish,
            "greet": greet, "card": card, "santa": santa, "help": help_}


async def run_cmd(m, first: str) -> None:
    fn = HANDLERS.get(ALIASES.get(first, ""))
    if fn:
        try:
            await fn(m, first)
        except Exception as e:
            print("newyear: ошибка команды", first, e)
