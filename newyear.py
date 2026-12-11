"""🎄 Новогодний модуль. Подключение — функция setup(); удаление — см. NY_README.md.

Файлы (все лежат рядом с mute_bot.py):
  newyear.py       — подключение (этот файл)
  ny_commands.py   — команды в бизнес-чатах (.ёлка, .отсчёт, .поздравь, .открытка …)
  ny_announce.py   — сообщение «Обновление» с кнопками-категориями и раздел в админ-панели
  ny_config.py     — настройки, состояние, дата сезона
  ny_updates.json  — текст обновления (правится без перезапуска)
  ny.js, ny.css    — снег, тема и конфетти для мини-приложения
"""
import os

from aiohttp import web

from ny_config import C, enabled

WEB_DIR = os.path.dirname(os.path.abspath(__file__))

NY_STYLES = {
    "ny_winter": ("❄️ Зимняя сказка", ("зима", "зимняя", "новогодний", "winter"),
                  "Restyle this photo as a magical winter fairy tale: falling snow, soft blue twilight, warm glowing "
                  "string lights, frosty air, cozy New Year atmosphere."),
    "ny_santa": ("🎅 Санта", ("санта", "santa"),
                 "Add a red Santa Claus hat to the main person or subject and warm festive Christmas lights in the "
                 "background, keeping the face and identity unchanged."),
    "ny_globe": ("🔮 Снежный шар", ("шар", "глобус", "globe"),
                 "Place the main subject of this photo inside a glass snow globe with swirling snowflakes, "
                 "a small snowy base and festive lights."),
}


def setup(dp, bot, app=None, **ctx) -> None:
    for k, v in ctx.items():
        setattr(C, k, v)
    C.bot = bot
    C.help_ttl = ctx.get("help_ttl", 20)
    import ny_announce as announce
    dp.include_router(announce.router)
    if enabled() and getattr(C, "PHOTO_STYLES", None) is not None:
        C.PHOTO_STYLES.update(NY_STYLES)             # новые стили для .стилизация
    if app is not None:
        async def ny_file(req: web.Request) -> web.StreamResponse:
            name = req.match_info["name"]
            path = os.path.join(WEB_DIR, name)
            if name not in ("ny.js", "ny.css") or not enabled() or not os.path.exists(path):
                return web.Response(status=404)
            return web.FileResponse(path, headers={"Cache-Control": "no-cache"})
        app.router.add_get("/ny/{name}", ny_file)
    print("🎄 newyear: подключён, включён =", enabled())


def is_cmd(first: str) -> bool:
    import ny_commands as commands
    return enabled() and commands.is_cmd(first)


async def run_cmd(m, first: str) -> None:
    import ny_commands as commands
    await commands.run_cmd(m, first)


def menu_items() -> list[tuple[str, str, str]]:
    """Кнопка для admin menu_view(): (право, текст, callback_data)."""
    return [("bc", "🎄 Обновление", "ny:adm")] if enabled() else []
