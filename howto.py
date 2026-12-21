"""Обучение «Как пользоваться ботом»: темы, обложки и анимации (рисуются Pillow на холсте бота)."""
import io

W, H = 720, 900
BG = ((14, 26, 66), (38, 98, 200))
WHITE, INK, GREY = (255, 255, 255), (28, 33, 41), (125, 133, 145)
BLUE, GREEN = (42, 140, 232), (52, 170, 90)

# код: (кнопка, заголовок на картинке, команда, подпись под гифкой)
TOPICS = {
    "ai": ("🤖 Ответ ИИ", "ИИ отвечает за тебя", ".ии вежливо откажи",
           "Напиши <code>.ии</code> в личном чате, и ИИ составит ответ по переписке. После команды можно добавить указание."),
    "code": ("💻 Код", "Код по задаче", ".код калькулятор на python",
             "<code>.код задача</code>: бот напишет код и пришлёт файлом. В чате с ботом есть режим /code."),
    "draw": ("🎨 Рисование", "Картинка по описанию", ".рисуй кот в космосе",
             "<code>.рисуй описание</code>: чем подробнее опишешь, тем лучше картинка."),
    "photo": ("🖼 Фото", "Улучшить или изменить фото", ".улучши",
              "Ответь на фото: <code>.улучши</code>, <code>.реставрация</code>, <code>.стилизация аниме</code> "
              "или <code>.фото что изменить</code>. Можно просто прислать фото боту."),
    "voice": ("🎙 Голосовые", "Голосовое в текст", ".текст",
              "Ответь <code>.текст</code> на голосовое или кружок: расшифровка придёт в чат с ботом. "
              "Обратно: <code>.озвучь текст</code>."),
    "mute": ("🔇 Мут", "Замутить собеседника", ".мут",
             "<code>.мут</code>: новые сообщения собеседника удаляются. Снять: <code>.размут</code>."),
    "afk": ("💤 Автоответ", "Отвечает, пока тебя нет", ".афк буду через час",
            "<code>.афк текст</code> включает автоответчик, повторный <code>.афк</code> выключает. "
            "<code>.афк ии</code>: отвечать будет ИИ."),
    "inline": ("🔎 Гифки и фото", "Поиск в любом чате", "@{bot} гиф смеюсь",
               "В любом чате напиши <code>@{bot} гиф смеюсь</code> или <code>@{bot} закат</code> и выбери результат."),
}


def caption(key: str, uname: str) -> str:
    title, head, _, text = TOPICS[key]
    return f"<b>{head}</b>\n{text.replace('{bot}', uname)}"


def cover(Cv, title: str, lines: list[str]) -> bytes:
    cv = Cv(W, H, *BG)
    cv.text((W / 2, 110), title, 46, WHITE, True, "mm")
    y = 220
    for n, line in enumerate(lines, 1):
        cv.rr((50, y, W - 50, y + 100), 28, WHITE)
        cv.circle((112, y + 50), 30, BLUE)
        cv.text((112, y + 50), str(n), 32, WHITE, True, "mm")
        cv.text((165, y + 50), line, 32, INK, True, "lm")
        y += 130
    cv.pill(W / 2, H - 60, "Выбери кнопкой ниже", 28, (20, 40, 90), WHITE, h=60)
    return cv.done()


def _bubble(cv, y, text, mine=False, color=None):
    w = cv.tw(text, 28) + 52
    x = W - 50 - w if mine else 50
    cv.rr((x, y, x + w, y + 66), 26, color or (BLUE if mine else WHITE))
    cv.text((x + 26, y + 33), text, 28, WHITE if mine or color else INK, False, "lm")
    return y + 82


def _picture(cv, x, y, w, h, bright=True):
    cv.rr((x, y, x + w, y + h), 24, (120, 190, 240) if bright else (130, 135, 140))
    cv.circle((x + w * .75, y + h * .28), 34, (255, 205, 60) if bright else (175, 175, 170))
    cv.poly([(x + 20, y + h - 20), (x + w * .38, y + h * .42), (x + w * .66, y + h - 20)],
            (60, 150, 90) if bright else (95, 100, 100))
    cv.poly([(x + w * .42, y + h - 20), (x + w * .68, y + h * .55), (x + w - 20, y + h - 20)],
            (45, 120, 75) if bright else (80, 85, 85))


def _space_cat(cv, x, y):
    cv.rr((x, y, x + 400, y + 300), 24, (24, 30, 80))
    for sx, sy in ((40, 40), (120, 90), (330, 40), (370, 230), (60, 240), (240, 30)):
        cv.circle((x + sx, y + sy), 4, WHITE)
    cx, cy, fur = x + 200, y + 165, (255, 165, 80)
    cv.poly([(cx - 80, cy - 30), (cx - 70, cy - 110), (cx - 20, cy - 70)], fur)
    cv.poly([(cx + 80, cy - 30), (cx + 70, cy - 110), (cx + 20, cy - 70)], fur)
    cv.circle((cx, cy), 85, fur)
    for dx in (-30, 30):
        cv.circle((cx + dx, cy - 15), 13, INK)
        cv.circle((cx + dx + 4, cy - 19), 4, WHITE)
    cv.poly([(cx - 10, cy + 18), (cx + 10, cy + 18), (cx, cy + 30)], (200, 80, 90))


def _result(cv, key, y):
    if key == "ai":
        _bubble(cv, y, "Спасибо, но в этот раз я пас!", True)
    elif key == "code":
        cv.rr((150, y, W - 50, y + 250), 24, (30, 34, 46))
        for i, (s, col) in enumerate((("a = float(input())", (130, 210, 255)), ("b = float(input())", (130, 210, 255)),
                                      ("print(a + b)", (150, 230, 150)))):
            cv.text((180, y + 48 + i * 46), s, 28, col, False, "lm")
        cv.rr((174, y + 180, W - 74, y + 232), 16, BLUE)
        cv.text(((W + 100) / 2, y + 206), "calculator.py", 26, WHITE, True, "mm")
    elif key == "draw":
        _space_cat(cv, W - 450, y)
    elif key == "photo":
        _picture(cv, W - 450, y, 400, 250)
    elif key == "voice":
        cv.text((50, y + 16), "В чате с ботом:", 24, GREY, True, "lm")
        _bubble(cv, y + 40, "«Привет, буду в семь»")
    elif key == "mute":
        cv.pill(W / 2, y + 30, "Собеседник замучен", 26, WHITE, (70, 100, 130), h=54)
        cv.pill(W / 2, y + 100, "Его новое сообщение удалено", 26, WHITE, (200, 80, 80), h=54)
    elif key == "afk":
        y = _bubble(cv, y, "Ты где?")
        _bubble(cv, y, "буду через час", True, GREEN)


def _frame(Cv, key: str, uname: str, step: int) -> bytes:
    """Шаги: 0 — набираем команду, 1 — набрана, 2 — отправлена, 3 — результат."""
    _, head, cmd, _ = TOPICS[key]
    cmd = cmd.replace("{bot}", uname)
    cv = Cv(W, H, (214, 228, 240), (214, 228, 240))
    cv.rr((0, 0, W, 100), 0, BG[1])
    cv.text((W / 2, 50), head, 34, WHITE, True, "mm")
    y = 130
    if key in ("ai", "mute"):
        y = _bubble(cv, y, "Пойдёшь с нами сегодня?" if key == "ai" else "Спам спам спам!")
    elif key == "photo":
        _picture(cv, 50, y, 400, 250, bright=False)
        y += 266
    elif key == "voice":
        cv.rr((50, y, 420, y + 80), 30, WHITE)
        cv.circle((95, y + 40), 28, BLUE)
        cv.poly([(86, y + 26), (86, y + 54), (110, y + 40)], WHITE)
        for i, h in enumerate((14, 30, 44, 22, 36, 18, 42, 26, 12, 32, 20, 16)):
            cv.line([(145 + i * 21, y + 40 - h / 2), (145 + i * 21, y + 40 + h / 2)], BLUE, 6)
        y += 96
    if key == "inline":
        if step >= 2:                       # над полем ввода появляются результаты
            for i, col in enumerate(((255, 190, 80), (150, 120, 230), (90, 190, 140))):
                x = 30 + i * 225
                cv.rr((x, 560, x + 210, 770), 20, col)
                cv.circle((x + 105, 650), 55, (255, 225, 90))
                for dx in (-20, 20):
                    cv.circle((x + 105 + dx, 632), 8, INK)
                cv.d.pieslice(cv._s((x + 75, 640, x + 135, 690)), 0, 180, fill=INK)
                cv.text((x + 20, 748), "GIF", 24, WHITE, True, "lm")
        if step == 3:
            cv.rr((30, 560, 240, 770), 20, outline=(255, 170, 0), w=8)
            cv.pill(W / 2, 480, "Нажми — и гифка уйдёт в чат", 28, INK, WHITE, h=60)
    elif step >= 2:
        y = _bubble(cv, y, cmd, True)
        if step == 3:
            _result(cv, key, y)
    cv.rr((0, H - 100, W, H), 0, WHITE)
    typed = cmd[:len(cmd) // 2] if step == 0 else (cmd if step == 1 or key == "inline" else "")
    cv.text((40, H - 50), typed + "|" if typed else "Сообщение", 30, INK if typed else GREY, False, "lm")
    cv.circle((W - 60, H - 50), 34, BLUE)
    cv.poly([(W - 73, H - 66), (W - 40, H - 50), (W - 73, H - 34)], WHITE)
    return cv.done()


def gif(Cv, key: str, uname: str) -> bytes:
    from PIL import Image
    frames = [Image.open(io.BytesIO(_frame(Cv, key, uname, s))).convert("RGB").quantize(128, dither=0)
              for s in range(4)]
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=[700, 900, 1100, 3500], loop=0)
    return buf.getvalue()
