"""Local CLI for personal handwriting profiles."""

import argparse
import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat

import renderer as r


DEFAULT = r.ABC + r.ABC.upper() + "0123456789№.,:;!?-()«»+/=%"
EFFECTS = dict(camera=0.7, pressure=0.8, fatigue=0.85, corrections=0.3, dots=0.09, retrace=0.16)
SIZE = (2000, 2828)


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def cell(index):
    return 100 + index % 10 * 180, 100 + index // 10 * 180


def init(args):
    alphabet = args.from_text.read_text(encoding="utf-8-sig") if args.from_text else args.chars
    chars = "".join(dict.fromkeys("".join(alphabet.split())))
    if not 1 <= len(chars) <= 140:
        raise ValueError("Нужно от 1 до 140 разных знаков")
    font = None
    for name in (
        [args.label_font]
        if args.label_font
        else ["arial.ttf", "DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"]
    ):
        try:
            font = ImageFont.truetype(name, 26)
            break
        except OSError:
            if args.label_font:
                raise
    folder = args.folder
    folder.mkdir(parents=True, exist_ok=False)
    paper = Image.new("L", SIZE, 255)
    draw = ImageDraw.Draw(paper)
    for i, char in enumerate(chars):
        x, y = cell(i)
        draw.rectangle((x, y, x + 180, y + 180), outline=145, width=2)
        draw.line((x + 6, y + 130, x + 174, y + 130), fill=212, width=2)
        draw.text(
            (x + 7, y + 1),
            f"{i + 1} {char}" if font else str(i + 1),
            fill=90,
            font=font or ImageFont.load_default(size=24),
        )
    paper.save(folder / "template.png", dpi=(242, 242))
    (folder / "map.txt").write_text(
        "".join(f"{i + 1} {c}\n" for i, c in enumerate(chars)), encoding="utf8"
    )
    write(
        folder / "profile.json",
        dict(chars=chars, sheets=["filled.png"], rows=26, backgrounds=[], effects=EFFECTS),
    )
    return dict(profile=str(folder / "profile.json"), labeled=bool(font), cells=len(chars))


def quad(points, size):
    w, h = size
    if not isinstance(points, list) or len(points) != 4:
        raise ValueError("Нужны четыре угла по часовой стрелке от верхнего левого")
    for x, y in points:
        if not (0 <= x <= w and 0 <= y <= h):
            raise ValueError(f"Координаты за пределами фото {w}x{h}")
    for i in range(4):
        a, b, c = points[i - 2], points[i - 1], points[i]
        if (b[0] - a[0]) * (c[1] - a[1]) <= (b[1] - a[1]) * (c[0] - a[0]):
            raise ValueError("Проверь порядок углов и площадь четырёхугольника")
    return points


def read_sheet(entry, base, chars, glyphs):
    entry = {"file": entry} if isinstance(entry, str) else entry
    with Image.open(base / entry["file"]) as raw:
        im = ImageOps.exif_transpose(raw).convert("L")
    if "quad" in entry:
        a, b, c, d = quad(entry["quad"], im.size)
        im = im.transform(SIZE, Image.Transform.QUAD, (*a, *d, *c, *b), Image.Resampling.BICUBIC)
    else:
        if abs(im.width / im.height - SIZE[0] / SIZE[1]) > 0.035:
            raise ValueError("Выровняй шаблон по границам A4 или задай quad")
        im = im.resize(SIZE, Image.Resampling.LANCZOS)
    for i, char in enumerate(chars):
        x, y = cell(i)
        area = im.crop((x + 9, y + 39, x + 171, y + 171))
        white = ImageStat.Stat(area).median[0]
        mask = area.point(lambda level: min(255, max(0, (white - level - 55) * 3)))
        if sum(mask.histogram()[60:]) < 20:
            continue
        box = mask.getbbox()
        tile = mask.crop(box)
        factor = 0.68
        tile = tile.resize(
            (max(1, round(tile.width * factor)), max(1, round(tile.height * factor))),
            Image.Resampling.LANCZOS,
        )
        glyphs.setdefault(char, []).append((tile, round((91 - box[1]) * factor)))


def load_font(path, needed, glyphs):
    font = ImageFont.truetype(str(path), 94)
    missing = bytes(font.getmask("\U0010ffff"))
    for c in needed:
        if c in glyphs:
            continue
        pixels, (_, top) = font.getmask2(c, anchor="ls")
        if not pixels.getbbox() or bytes(pixels) == missing:
            continue
        tile = Image.frombytes("L", pixels.size, bytes(pixels))
        glyphs[c] = [(tile, -top)]


def configure(path, text):
    base = path.parent
    cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    unknown = set(cfg) - {"font", "fallback", "chars", "sheets", "rows", "backgrounds", "effects"}
    if unknown:
        raise ValueError(f"Неизвестные ключи профиля {sorted(unknown)}")
    r.ROWS = cfg.get("rows", 26)
    if type(r.ROWS) is not int or not 4 <= r.ROWS <= 80:
        raise ValueError("rows должен быть целым от 4 до 80")
    r.EFFECTS = EFFECTS | cfg.get("effects", {})
    for key, value in r.EFFECTS.items():
        if key not in EFFECTS or type(value) not in (float, int) or not 0 <= value <= 1:
            raise ValueError(f"Проверь effects.{key}, допустим диапазон от 0 до 1")
    needed = sorted(set("".join(text.split())))
    r.GLYPHS = {}
    if cfg.get("font"):
        load_font(base / cfg["font"], needed, r.GLYPHS)
    else:
        if not cfg.get("sheets") or not 1 <= len(cfg["chars"]) <= 140:
            raise ValueError("Нужны font или sheets и chars")
        for sheet in cfg["sheets"]:
            read_sheet(sheet, base, cfg["chars"], r.GLYPHS)
    fallback = set(needed) - r.GLYPHS.keys()
    if fallback and cfg.get("fallback"):
        load_font(base / cfg["fallback"], needed, r.GLYPHS)
    missing = "".join(sorted(set(needed) - r.GLYPHS.keys()))
    if missing:
        raise ValueError(f"Нет начертаний [{missing}]. Проверь ячейки, chars и покрытие шрифта")
    backgrounds = cfg.get("backgrounds", [])
    groups = {"left": [], "right": []}
    for bg in backgrounds:
        if bg["side"] not in groups:
            raise ValueError("side должен быть left или right")
        bg["file"] = base / bg["file"]
        with Image.open(bg["file"]) as raw:
            size = ImageOps.exif_transpose(raw).size
        quad(bg["quad"], size)
        if "neighbor" in bg:
            if bg["side"] != "right" or not 0.01 <= bg.get("fraction", 0.1) <= 1:
                raise ValueError("neighbor требует right и fraction от 0.01 до 1")
            quad(bg["neighbor"], size)
        groups[bg["side"]].append(bg)
    if backgrounds and not all(groups.values()):
        raise ValueError("Для ротации добавь фотографии обеих сторон или оставь backgrounds пустым")
    return groups, "".join(sorted(fallback))


def rotation(pool, rng):
    if not pool:
        while True:
            yield None
    last = None
    while True:
        rng.shuffle(pool)
        if len(pool) > 1 and pool[0] is last:
            pool[0], pool[1] = pool[1], pool[0]
        yield from pool
        last = pool[-1]


def process(args):
    text = args.source.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError("Пустой текст")
    groups, fallback = configure(args.profile, text)
    pages = list(r.layout(text))
    info = dict(
        pages=len(pages),
        rows=r.ROWS,
        effects=r.EFFECTS,
        fallback=fallback,
        backgrounds={key: len(pool) for key, pool in groups.items()},
    )
    if args.command == "check":
        return info
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    seed = args.seed if args.seed is not None else random.SystemRandom().getrandbits(53)
    rng = random.Random(seed)
    streams = {s: rotation(pool, random.Random(f"{seed}/{s}")) for s, pool in groups.items()}
    total = sum(map(len, pages))
    previous = None
    files = []
    for i, page in enumerate(pages):
        side = ("left", "right")[i % 2]
        bg = next(streams[side])
        ink = r.page_ink(page, rng, i, total)
        image = r.photograph(ink, bg, previous, rng)
        name = f"{i + 1:03}.jpg"
        image.save(out / name, quality=95, subsampling=0)
        previous = ink if side == "left" else None
        files.append(dict(file=name, side=side, background=bg["file"].name if bg else None))
    info.update(seed=seed, files=files)
    write(out / "manifest.json", info)
    return info


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = Parser(description="Персональные рукописные конспекты")
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("init", help="Создать профиль и шаблон A4")
    start.add_argument("folder", type=Path)
    alphabet = start.add_mutually_exclusive_group()
    alphabet.add_argument("--chars", default=DEFAULT)
    alphabet.add_argument("--from-text", type=Path)
    start.add_argument("--label-font")
    for cmd in ("check", "render"):
        p = sub.add_parser(cmd)
        p.add_argument("profile", type=Path)
        p.add_argument("source", type=Path)
        if cmd == "render":
            p.add_argument("output", type=Path)
            p.add_argument("--seed", type=int)
    args = parser.parse_args()
    return init(args) if args.command == "init" else process(args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.stderr.reconfigure(encoding="utf8")
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        Image.DecompressionBombError,
    ) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)
