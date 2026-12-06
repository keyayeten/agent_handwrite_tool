"""Рисование текста на нормализованном листе. Один профиль на процесс."""

import math
import random
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

WIDTH = 2070
ABC = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
ROWS = 26
GLYPHS = {}
EFFECTS = {}


def advance(char):
    if char == " ":
        return 47
    return max(item[0].width for item in GLYPHS[char]) + 8


def measure(text):
    return sum(map(advance, text))


def wrap(text):
    """Переносим слова по ширине, длинную ссылку делим без добавления дефисов."""
    for paragraph in text.strip().splitlines():
        line = ""
        used = 0
        for word in paragraph.split():
            size = measure(word)
            if line and used + advance(" ") + size > WIDTH:
                yield line
                line = ""
                used = 0
            if line:
                line += " "
                used += advance(" ")
            if size <= WIDTH:
                line += word
                used += size
                continue
            for char in word:
                if used + advance(char) > WIDTH:
                    yield line
                    line = ""
                    used = 0
                line += char
                used += advance(char)
        yield line


def paragraph_role(paragraph, first, after_gap):
    if not paragraph or re.match(r"^(?:\d+[.)]|[-*•])\s", paragraph):
        return "body"
    if (
        (first or after_gap)
        and len(paragraph) <= 45
        and measure(paragraph) < WIDTH * 0.85
        and paragraph[0].isupper()
        and not paragraph.endswith((".", ",", ";", "!"))
        and "=" not in paragraph
        and (first or not paragraph.endswith("?"))
    ):
        return "heading"
    return "paragraph"


def layout(text):
    """Помечаем начало исходного абзаца до разбиения на листы."""
    page = []
    paragraphs = [p.strip() for p in text.strip().splitlines()]
    for index, paragraph in enumerate(paragraphs):
        if not page and not paragraph:
            continue
        role = paragraph_role(paragraph, index == 0, index > 0 and not paragraphs[index - 1])
        wrapped = wrap(paragraph) if paragraph else [""]
        for line in wrapped:
            page.append((line, role))
            role = "body"
            if len(page) == ROWS:
                yield page
                page = []
    if page:
        yield page


def pen_pressure(mask, rng, strength):
    """Нажим меняется медленно по строке и быстрее внутри отдельных букв."""
    if not strength:
        return mask
    field = Image.new("L", (max(2, mask.width // 35), 5))
    phase = rng.uniform(0, math.tau)
    field.putdata(
        [
            round(127 + 57 * math.sin(phase + x / 3) + rng.uniform(-70, 70))
            for _ in range(field.height)
            for x in range(field.width)
        ]
    )
    pressure = field.resize(mask.size, Image.Resampling.BICUBIC)
    # Расширяем штрих на долю пикселя после уменьшения до размера фото.
    wide = ImageChops.lighter(mask, ImageChops.offset(mask, 1, 1))
    wide = ImageChops.lighter(wide, ImageChops.offset(mask, -1, 0))
    dark = wide.point(lambda v: v * 1.15)
    light = mask.point(lambda v: v * 0.64)
    return Image.blend(mask, Image.composite(dark, light, pressure), strength)


def false_start(lines, rng, chance, roles=None):
    """Добавляем зачёркнутое начало слова только в свободное место строки."""
    if rng.random() >= chance:
        return None
    choices = []
    for row, line in enumerate(lines):
        if row == 0 or (roles and roles[row] == "heading"):
            continue
        if any(symbol in line for symbol in ("=", "://", "@")):
            continue
        spare = WIDTH - measure(line) - advance(" ")
        for word in re.finditer(r"(?<= )[а-яё]{5,}(?=[.,!?;: ]|$)", line):
            count = rng.randint(2, 4)
            prefix = word.group()[:count]
            if measure(prefix) <= spare:
                choices.append((row, word.start(), prefix))
    if not choices:
        return None
    row, start, prefix = rng.choice(choices)
    line = lines[row]
    extended = line[:start] + prefix + " " + line[start:]
    return row, extended, (start, start + len(prefix))


def handwriting(line, rng, title, strike=None, fatigue=0):
    mask = Image.new("L", (round(measure(line)) + 130 + 14 * line.count(" "), 176))
    pen = ImageDraw.Draw(mask)
    x = 36
    phase = rng.uniform(0, math.tau)
    details = random.Random(rng.getrandbits(64))
    letters = [i for i, char in enumerate(line) if char.isalpha()]
    retrace = None
    if not title and letters and details.random() < EFFECTS["retrace"]:
        retrace = details.choice(letters)
    wobble = 5 + 4 * fatigue
    jitter = 3 + 2 * fatigue
    tail = None
    for index, char in enumerate(line):
        if strike and index == strike[0]:
            strike_left = x - 4
        if strike and index == strike[1]:
            right = x + 20
            middle = (strike_left + right) / 2
            y = 84 + 5 * math.sin(x / 170 + phase)
            pen.line(
                [(strike_left, y + 8), (middle, y + rng.uniform(-4, 4)), (right, y - 10)],
                fill=245,
                width=rng.randint(4, 6),
            )
            if rng.random() < 0.5:
                pen.line(
                    [(right, y - 10), (middle, y + 7), (strike_left + 8, y + 15)], fill=215, width=3
                )
        if char == " ":
            x += rng.uniform(39, 55)
            tail = None
            continue
        glyph, baseline = rng.choice(GLYPHS[char])
        y = 107 + wobble * math.sin(x / 170 + phase) + rng.uniform(-jitter, jitter)
        points = joins(glyph, baseline) if char in ABC else None
        if tail and points and char not in "бтзэ" and rng.random() < 0.7:
            end = (x + points[0][0], y + points[0][1])
            if 2 < end[0] - tail[0] < 34:
                pen.line((tail, end), fill=165, width=3)
        tail = None
        if points and char in "аегёиклмнсухцшщяй":
            tail = (x + points[1][0], y + points[1][1])
        px, py = round(x), round(y - baseline)
        pen.bitmap((px, py), glyph, fill=rng.randint(185, 250))
        if title:
            pen.bitmap((px + 1, py), glyph, fill=210)
        if index == retrace:
            pen.bitmap((px + details.choice((-3, 3)), py + details.randint(-2, 2)), glyph, fill=240)
        x += advance(char)
    if title:
        # Небольшой изгиб и дрожание линии, проведённой одним движением.
        end = round(x) + details.randint(9, 24)
        steps = max(3, round((end - 30) / 85))
        slope = details.uniform(-6, 6)
        path = []
        for i in range(steps + 1):
            t = i / steps
            y = 139 + t * slope + 7 * math.sin(t * math.pi) + details.uniform(-3, 3)
            path.append((30 + (end - 30) * t, y))
        pen.line(path, fill=details.randint(185, 240), width=4, joint="curve")
    elif line and not re.search(r"[\d=+×÷/<>±√%]", line) and details.random() < EFFECTS["dots"]:
        px = details.choice((15, round(x) + 61))
        py = details.randint(43, 113)
        r = details.randint(3, 5)
        pen.ellipse((px - r, py - r, px + r, py + r + 1), fill=details.randint(165, 240))
    return mask.crop((0, 0, round(x) + 84, mask.height))


def joins(bitmap, baseline):
    def edge(top, bottom, last):
        band = bitmap.crop((0, baseline + top, bitmap.width, baseline + bottom))
        box = band.getbbox()
        if not box:
            return None
        x = box[2] - 1 if last else box[0]
        return x, top + band.crop((x, 0, x + 1, band.height)).getbbox()[1]

    a, b = edge(-29, -15, False), edge(-29, -14, True)
    return (a, b) if a and b else None


def line_scale(position, fullness):
    """Обратное отображение для сетки Pillow. Оба края строки остаются на месте."""
    crowding = min(1, max(0, (fullness - 0.83) / 0.17))
    end = min(1, max(0, (position - 0.65) / 0.35))
    return position - 0.075 * crowding * end * (1 - end), 1 - 0.21 * crowding * end


def framing(size, bounds, rng, strength):
    """Выбираем область исходного фото, которая целиком вмещает надпись."""
    w, h = size
    left, top, right, bottom = bounds
    marks = [(x, y) for x in (left - 9, right + 9) for y in (top - 9, bottom + 9)]
    angle = math.radians(rng.uniform(-5, 5)) * strength
    tilt_x = rng.uniform(-0.045, 0.045) * strength / w
    tilt_y = rng.uniform(-0.065, 0.065) * strength / h
    shift_x = rng.uniform(0.22, 0.78)
    shift_y = rng.uniform(0.04, 0.25)
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    for factor in (1, 0.8, 0.6, 0.4, 0.2, 0):
        a, b = math.cos(angle * factor), math.sin(angle * factor)
        p, q = tilt_x * factor, tilt_y * factor
        points = [
            ((a * x - b * y) / (1 + p * x + q * y), (b * x + a * y) / (1 + p * x + q * y))
            for x, y in corners
        ]
        xs, ys = zip(*points)
        dx, dy = max(xs) - min(xs), max(ys) - min(ys)
        scale = min((w - 4) / dx, (h - 4) / dy)
        tx = 2 + (w - 4 - scale * dx) * shift_x - scale * min(xs)
        ty = 2 + (h - 4 - scale * dy) * shift_y - scale * min(ys)
        frame = [(tx + scale * x, ty + scale * y) for x, y in points]
        # Все четыре угла текста должны лежать внутри каждой грани кадра.
        if all(
            (x1 - x0) * (y - y0) >= (y1 - y0) * (x - x0)
            for (x0, y0), (x1, y1) in zip(frame, frame[1:] + frame[:1])
            for x, y in marks
        ):
            return (
                scale * a + tx * p,
                -scale * b + tx * q,
                tx,
                scale * b + ty * p,
                scale * a + ty * q,
                ty,
                p,
                q,
            )
    return (1, 0, 0, 0, 1, 0, 0, 0)


def camera(photo, bounds, rng, strength):
    if not strength or not bounds:
        return photo
    transform = framing(photo.size, bounds, rng, strength)
    shot = photo.transform(
        photo.size, Image.Transform.PERSPECTIVE, transform, Image.Resampling.BICUBIC
    )

    # Мягкая граница тени и рассеянный свет из окна.
    direction = rng.uniform(0, math.tau)
    dx, dy = math.cos(direction), math.sin(direction)
    offset = rng.uniform(-0.55, 0.45)
    softness = rng.uniform(0.25, 0.85)
    depth = rng.uniform(0.12, 0.29) * strength
    light = Image.new("L", (48, 64))
    values = []
    for y in range(light.height):
        for x in range(light.width):
            distance = ((x - 23.5) * dx + (y - 31.5) * dy) / 28
            shadow = (1 + math.tanh((distance - offset) / softness)) / 2
            values.append(round(255 * (1 - depth * shadow)))
    light.putdata(values)
    light = light.resize(shot.size, Image.Resampling.BICUBIC)
    gain = 1 + strength * rng.uniform(0.012, 0.065)
    return ImageChops.multiply(shot.point(lambda v: v * gain), light.convert("RGB"))


def page_ink(page, rng, number, total_rows):
    lines, roles = zip(*page)
    ink = Image.new("L", (820, 40 * ROWS + 50))
    last_row = max(1, total_rows - 1)
    row_offset = number * ROWS
    pressure = EFFECTS["pressure"]
    corrections = EFFECTS["corrections"]
    pressure_rng = random.Random(rng.getrandbits(64))
    correction = false_start(lines, random.Random(rng.getrandbits(64)), corrections, roles)
    for row, line in enumerate(lines):
        if not line:
            continue
        title = roles[row] == "heading"
        fatigue = EFFECTS["fatigue"] * (row_offset + row) / last_row
        strike = None
        if correction and row == correction[0]:
            _, line, strike = correction
        # Помарка в одной строке не меняет начертания и освещение всей страницы.
        mask = handwriting(line, random.Random(rng.getrandbits(64)), title, strike, fatigue)
        mask = pen_pressure(mask, random.Random(pressure_rng.getrandbits(64)), pressure)
        start, span = 0, ink.width
        offset = rng.uniform(28, 61) if roles[row] == "paragraph" else rng.uniform(0, 12)
        natural_size = mask.width * span / (WIDTH + 130) * rng.uniform(0.96, 1.02)
        size = min(span - offset, natural_size * (1 - 0.04 * fatigue))
        if title and number == 0 and row == 0:
            offset = (span - size) / 2
        height = 64 if title else rng.uniform(54, 61) * (1 - 0.12 * fatigue)
        fullness = natural_size / (span - offset) if not title else 0
        baselines = [50 + row * 40] * 13
        edges = []
        top, bottom = baselines[0] - 43, baselines[0] + 24
        strip_height = bottom - top
        drift = rng.uniform(-3, 3)
        for i, y in enumerate(baselines):
            x = round(start + span * i / (len(baselines) - 1))
            position, scale_y = line_scale((x - start - offset) / size, fullness)
            u = position * mask.width
            ratio = mask.height / (height * scale_y)
            v = 107 - (y + drift - top) * ratio
            edges.append((x, (u, v, u, v + strip_height * ratio)))
        mesh = [
            ((2 * x0, 0, 2 * x1, 2 * strip_height), a + b[2:] + b[:2])
            for (x0, a), (x1, b) in zip(edges, edges[1:])
        ]
        strip = mask.transform(
            (ink.width * 2, strip_height * 2), Image.Transform.MESH, mesh, Image.Resampling.BILINEAR
        )
        strip = strip.resize((ink.width, strip_height), Image.Resampling.LANCZOS)
        existing = ink.crop((0, top, ink.width, bottom))
        ink.paste(ImageChops.lighter(existing, strip), (0, top))

    ink = ink.filter(ImageFilter.GaussianBlur(0.48))
    return ink


def project(ink, size, quad):
    """Обратная гомография из четырёх углов кадра в прямоугольник чернил."""
    a, b, c, d = quad

    def line(p, q):
        return (p[1] - q[1], q[0] - p[0], p[0] * q[1] - q[0] * p[1])

    def at(coeff, p):
        return coeff[0] * p[0] + coeff[1] * p[1] + coeff[2]

    # Координаты равны нулю на верхней и левой сторонах.
    u, v, r = line(d, a), line(a, b), line(b, c)
    scale = at(u, c) / at(v, c)
    k = (scale * at(v, d) - at(u, d)) / at(r, d)
    denom = [x + k * y for x, y in zip(u, r)]
    coeff = [x * ink.width for x in u] + [x * scale * ink.height for x in v] + denom[:2]
    return ink.transform(
        size, Image.Transform.PERSPECTIVE, [x / denom[2] for x in coeff], Image.Resampling.BICUBIC
    )


def photograph(ink, bg, previous, rng):
    if bg is None:
        paper = Image.new("RGB", (960, ink.height + 110), "#fdfbf4")
        draw = ImageDraw.Draw(paper)
        for x in range(10, paper.width, 20):
            draw.line((x, 0, x, paper.height), fill="#c4d5df")
        for y in range(5, paper.height, 20):
            draw.line((0, y, paper.width, y), fill="#c4d5df")
        layer = Image.new("L", paper.size)
        layer.paste(ink, (70, 55))
    else:
        with Image.open(bg["file"]) as raw:
            paper = ImageOps.exif_transpose(raw).convert("RGB")
        layer = project(ink, paper.size, bg["quad"])
    bounds = layer.getbbox()
    if previous is not None and bg and "neighbor" in bg:
        width = round(previous.width * bg.get("fraction", 0.1))
        strip = previous.crop((previous.width - width, 0, previous.width, previous.height))
        edge = project(strip, paper.size, bg["neighbor"])
        layer = ImageChops.lighter(layer, edge)
        if bounds and edge.getbbox():
            bounds = (min(23, bounds[0]), *bounds[1:])
    color = ImageOps.colorize(layer, "white", (25, 47, 138))
    return camera(ImageChops.multiply(paper, color), bounds, rng, EFFECTS["camera"])
