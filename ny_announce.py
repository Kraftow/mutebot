"""Сообщение «Обновление» с кнопками-категориями + раздел в админ-панели для его отправки."""
import asyncio
import time
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IKM

from ny_config import C, enabled, in_season, load_state, load_updates, save_state, toggle

router = Router(name="newyear")
JOB: dict | None = None


# ---------- Сообщение для пользователей ----------
def update_view(cat_id: str | None = None) -> tuple[str, IKM]:
    d = load_updates()
    cats = [c for c in d.get("categories", []) if c.get("items")]
    cat = next((c for c in cats if c.get("id") == cat_id), None) if cat_id else None
    title = escape(str(d.get("title", "🎄 Обновление")))
    if cat:
        body = "\n\n".join(f"▫️ {i}" for i in cat["items"])
        text = f"{cat.get('icon', '•')} <b>{escape(str(cat.get('name', '')))}</b>\n\n{body}"
    else:
        lines = [f"{c.get('icon', '•')} <b>{escape(str(c.get('name', '')))}</b> — {len(c['items'])}" for c in cats]
        text = f"<b>{title}</b>\n\n{escape(str(d.get('intro', '')))}\n\n" + "\n".join(lines)
        if d.get("outro"):
            text += f"\n\n<i>{escape(str(d['outro']))}</i>"
    rows, row = [], []
    for c in cats:
        mark = "▸ " if cat and c.get("id") == cat_id else ""
        row.append(IB(text=f"{mark}{c.get('icon', '')} {c.get('name', '')}"[:40], callback_data=f"nyu:c:{c.get('id')}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if cat:
        rows.append([IB(text="🏠 К списку обновлений", callback_data="nyu:h")])
    return text[:4000], IKM(inline_keyboard=rows)


async def _edit(cq: CallbackQuery, text: str, kb: IKM | None) -> None:
    try:
        await cq.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except TelegramBadRequest:
        pass                                    # «message is not modified» и т.п.


@router.callback_query(F.data.startswith("nyu:"))
async def user_cb(cq: CallbackQuery) -> None:
    if cq.message is None:
        await cq.answer()
        return
    parts = cq.data.split(":")
    text, kb = update_view(parts[2] if parts[1] == "c" and len(parts) > 2 else None)
    await _edit(cq, text, kb)
    await cq.answer()


# ---------- Раздел админ-панели ----------
def panel_view() -> tuple[str, IKM]:
    st = load_state()
    on = enabled()
    cats = load_updates().get("categories", [])
    text = ("🎄 <b>Новогоднее обновление</b>\n\n"
            f"Модуль: {'✅ включён' if on else '⛔ выключен'}"
            f"{'' if in_season() else ' (сезон закончился)'}\n"
            f"Разделов в сообщении: <b>{len(cats)}</b> (правятся в <code>ny_updates.json</code>)\n")
    last = st.get("last_send")
    if last:
        text += f"Последняя рассылка: {last.get('when', '')}, доставлено {last.get('ok', 0)} из {last.get('total', 0)}\n"
    if JOB and not JOB["done"]:
        text += f"\n📤 Идёт отправка: {JOB['ok'] + JOB['fail'] + JOB['blocked']} из {JOB['total']}"
    rows = [[IB(text="👁 Предпросмотр", callback_data="ny:pv"), IB(text="📤 Отправить", callback_data="ny:send")]]
    if JOB and not JOB["done"]:
        rows.append([IB(text="🔄 Обновить", callback_data="ny:adm"), IB(text="⛔ Остановить", callback_data="ny:cancel")])
    rows.append([IB(text="⏸ Выключить модуль" if on else "▶️ Включить модуль", callback_data="ny:tog")])
    rows.append([IB(text="⬅️ В меню", callback_data="adm:menu")])
    return text, IKM(inline_keyboard=rows)


async def _run(job: dict, ids: list[int]) -> None:
    text, kb = update_view()
    for uid in ids:
        if job["cancelled"]:
            break
        try:
            try:
                await C.bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
                await C.bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
            job["ok"] += 1
        except TelegramForbiddenError:
            job["blocked"] += 1
        except Exception:
            job["fail"] += 1
        await asyncio.sleep(getattr(C, "bc_delay", 0.05))
    job["done"] = True
    st = load_state()
    st["last_send"] = {"when": time.strftime("%d.%m %H:%M"), "ok": job["ok"], "total": job["total"]}
    save_state(st)
    try:
        word = "остановлена" if job["cancelled"] else "завершена"
        await C.bot.send_message(job["by"], f"🎄 Рассылка обновления {word}\n✅ Доставлено: {job['ok']}\n"
                                            f"🚫 Заблокировали бота: {job['blocked']}\n❌ Ошибок: {job['fail']}")
    except Exception:
        pass


@router.callback_query(F.data.startswith("ny:"))
async def admin_cb(cq: CallbackQuery) -> None:
    global JOB
    uid = cq.from_user.id
    if not C.is_panel_admin(uid) or not C.has_perm(uid, "bc") or cq.message is None:
        await cq.answer("Нет доступа", show_alert=True)
        return
    parts = cq.data.split(":")
    act, arg = parts[1], (parts[2] if len(parts) > 2 else "")

    if act == "adm":
        await _edit(cq, *panel_view())
    elif act == "pv":
        text, kb = update_view()
        try:
            await C.bot.send_message(uid, "🧪 Предпросмотр:\n\n" + text, reply_markup=kb, parse_mode="HTML")
        except Exception as e:
            await cq.answer(f"Ошибка разметки: {e}"[:190], show_alert=True)
            return
        await cq.answer("Предпросмотр отправлен тебе в личку")
        return
    elif act == "send":
        rows = [[IB(text=f"{name} — {len(C.audience(a))}", callback_data=f"ny:aud:{a}")] for a, name in C.BC_AUD_NAMES.items()]
        rows.append([IB(text="⬅️ Назад", callback_data="ny:adm")])
        await _edit(cq, "📤 <b>Кому отправить обновление?</b>", IKM(inline_keyboard=rows))
    elif act == "aud" and arg in C.BC_AUD_NAMES:
        n = len(C.audience(arg))
        kb = IKM(inline_keyboard=[[IB(text="✅ Отправить", callback_data=f"ny:go:{arg}"),
                                   IB(text="❌ Отмена", callback_data="ny:adm")]])
        await _edit(cq, f"Отправить обновление: <b>{escape(C.BC_AUD_NAMES[arg])}</b> ({n} чел.)?\n"
                        "Если не уверен — сначала нажми «Предпросмотр».", kb)
    elif act == "go" and arg in C.BC_AUD_NAMES:
        if JOB and not JOB["done"]:
            await cq.answer("Другая отправка ещё идёт", show_alert=True)
            return
        ids = C.audience(arg)
        if not ids:
            await cq.answer("В этой группе нет получателей", show_alert=True)
            return
        JOB = {"total": len(ids), "ok": 0, "fail": 0, "blocked": 0, "done": False, "cancelled": False, "by": uid}
        asyncio.create_task(_run(JOB, ids))
        await _edit(cq, *panel_view())
        await cq.answer(f"Отправляю {len(ids)} получателям")
        return
    elif act == "cancel":
        if JOB and not JOB["done"]:
            JOB["cancelled"] = True
        await cq.answer("Останавливаю…")
        return
    elif act == "tog":
        if not C.is_main(uid):
            await cq.answer("Только главные админы", show_alert=True)
            return
        toggle()
        await _edit(cq, *panel_view())
    await cq.answer()
