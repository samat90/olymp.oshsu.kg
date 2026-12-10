"""Обложки и рисованные картинки для викторин из s02.py (Pillow, без внешних файлов).

    python3 own_pics.py <папка вывода>

Для каждой викторины кладёт <ключ>/cover.jpg (800x450) и рисованные картинки вопросов qNN.jpg,
а также credits.json с пометкой own: build_themed.py не подписывает такие картинки как фото.
"""
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

BOLD = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
REG = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
if not os.path.exists(BOLD):
    BOLD, REG = 'C:/Windows/Fonts/arialbd.ttf', 'C:/Windows/Fonts/arial.ttf'
W, H = 800, 450


def font(path, size):
    return ImageFont.truetype(path, size)


def gradient(c1, c2):
    img = Image.new('RGB', (W, H))
    px = img.load()
    for y in range(H):
        for x in range(W):
            t = (x * 0.4 + y) / (W * 0.4 + H)
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return img


def wrap(draw, text, fnt, width):
    lines, cur = [], ''
    for word in text.split():
        trial = (cur + ' ' + word).strip()
        if draw.textlength(trial, font=fnt) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def cover(title, sub, c1, c2, deco):
    img = gradient(c1, c2)
    d = ImageDraw.Draw(img, 'RGBA')
    deco(d)
    size = 64
    while True:
        f = font(BOLD, size)
        lines = wrap(d, title, f, W - 120)
        if len(lines) <= 3 and all(d.textlength(l, font=f) <= W - 120 for l in lines):
            break
        size -= 4
    total = len(lines) * int(size * 1.2)
    y = (H - total) // 2 - 20
    for l in lines:
        w = d.textlength(l, font=f)
        d.text(((W - w) / 2 + 3, y + 3), l, font=f, fill=(0, 0, 0, 90))
        d.text(((W - w) / 2, y), l, font=f, fill=(255, 255, 255))
        y += int(size * 1.2)
    f2 = font(REG, 28)
    w = d.textlength(sub, font=f2)
    d.text(((W - w) / 2, H - 80), sub, font=f2, fill=(255, 255, 255, 230))
    return img


def circles(d, pts):
    for x, y, r, a in pts:
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, a))


def deco_otkuda(d):
    circles(d, [(90, 80, 70, 40), (700, 360, 110, 35), (650, 70, 40, 50), (120, 380, 50, 45)])
    # горный силуэт
    d.polygon([(0, 450), (0, 360), (120, 270), (200, 330), (320, 220), (440, 340), (560, 260), (680, 340), (800, 290), (800, 450)], fill=(0, 0, 0, 60))


def deco_igry(d):
    # пиксельные блоки в стиле тетриса
    cells = [(0, 0), (1, 0), (2, 0), (1, 1)]
    for (ox, oy, col) in [(40, 40, (255, 90, 120, 120)), (620, 300, (90, 220, 255, 120)), (680, 60, (255, 210, 80, 120)), (60, 320, (120, 255, 140, 120))]:
        for cx, cy in cells:
            d.rectangle((ox + cx * 36, oy + cy * 36, ox + cx * 36 + 33, oy + cy * 36 + 33), fill=col)


def deco_chto(d):
    circles(d, [(110, 110, 46, 70), (680, 90, 28, 70), (730, 330, 80, 40), (90, 340, 36, 60), (400, 400, 20, 80)])
    for k in range(5):
        a = k * 1.2
        d.line([(60 + k * 30, 440), (160 + k * 60, 380 - k * 20)], fill=(255, 255, 255, 60), width=3)


def deco_lishniy(d):
    # ряд фигур, одна из которых другая
    xs = [120, 280, 440, 600]
    for i, x in enumerate(xs):
        if i == 2:
            d.polygon([(x, 30), (x + 40, 95), (x - 40, 95)], fill=(255, 225, 90, 190))
        else:
            d.ellipse((x - 38, 25, x + 38, 101), fill=(255, 255, 255, 120))
    d.text((700, 10), '?', font=font(BOLD, 110), fill=(255, 255, 255, 120))


def cell_row(n):
    """Прямоугольники клеток на белом поле: возвращает (img, draw, boxes)."""
    img = Image.new('RGB', (W, H), (250, 246, 238))
    d = ImageDraw.Draw(img)
    gap = 24
    cw = (W - 2 * 50 - (n - 1) * gap) // n
    boxes = []
    for i in range(n):
        x0 = 50 + i * (cw + gap)
        box = (x0, 100, x0 + cw, 100 + cw)
        d.rounded_rectangle(box, 18, fill=(255, 255, 255), outline=(60, 70, 90), width=4)
        boxes.append(box)
    return img, d, boxes


def question_mark(d, box):
    f = font(BOLD, 110)
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    w = d.textlength('?', font=f)
    d.text((cx - w / 2, cy - 75), '?', font=f, fill=(200, 80, 60))


def arrow(d, cx, cy, direction, r=60, col=(40, 90, 160)):
    # direction: 0 вверх, 1 вправо, 2 вниз, 3 влево
    pts = [(0, -r), (r * 0.7, 0), (r * 0.25, 0), (r * 0.25, r), (-r * 0.25, r), (-r * 0.25, 0), (-r * 0.7, 0)]
    a = direction * math.pi / 2
    rot = [(cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)) for x, y in pts]
    d.polygon(rot, fill=col)


def pic_arrows():
    img, d, boxes = cell_row(4)
    for i, b in enumerate(boxes[:3]):
        arrow(d, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2 + 2, i)
    question_mark(d, boxes[3])
    return img


def tri_dots(n):
    """Точки треугольником: для 1, 3, 6, 10 — ряды 1..k."""
    rows = {1: 1, 3: 2, 6: 3, 10: 4}[n]
    pts = []
    for r in range(rows):
        for c in range(r + 1):
            pts.append((c - r / 2, r - (rows - 1) / 2))
    return pts


def pic_dots():
    img, d, boxes = cell_row(4)
    for n, b in zip((1, 3, 6), boxes[:3]):
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        for px, py in tri_dots(n):
            x, y = cx + px * 36, cy + py * 34
            d.ellipse((x - 11, y - 11, x + 11, y + 11), fill=(40, 90, 160))
    question_mark(d, boxes[3])
    return img


def star(d, cx, cy, r, n, col):
    pts = []
    for i in range(2 * n):
        rr = r if i % 2 == 0 else r * (0.42 if n == 5 else 0.52)
        a = -math.pi / 2 + i * math.pi / n
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=col)


def label(d, box, text):
    f = font(BOLD, 36)
    w = d.textlength(text, font=f)
    d.text(((box[0] + box[2]) / 2 - w / 2, box[3] + 18), text, font=f, fill=(60, 70, 90))


def pic_stars():
    img, d, boxes = cell_row(4)
    for i, b in enumerate(boxes):
        star(d, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, 70, 6 if i == 2 else 5, (230, 170, 30))
        label(d, b, str(i + 1))
    return img


def pic_dot_squares():
    img, d, boxes = cell_row(4)
    for i, b in enumerate(boxes):
        s = 52
        x0, y0 = (b[0] + b[2]) / 2 - s, (b[1] + b[3]) / 2 - s
        d.rectangle((x0, y0, x0 + 2 * s, y0 + 2 * s), fill=(120, 170, 230), outline=(30, 60, 110), width=3)
        px = x0 + 2 * s - 18 if i == 1 else x0 + 18
        d.ellipse((px - 9, y0 + 18 - 9, px + 9, y0 + 18 + 9), fill=(255, 255, 255), outline=(30, 60, 110), width=2)
        label(d, b, str(i + 1))
    return img


COVERS = {
    'otkuda': ('Откуда такое название?', '25 вопросов о происхождении слов', (30, 110, 160), (20, 160, 120), deco_otkuda),
    'igry': ('Игры: от Тетриса до Minecraft', '25 вопросов о видеоиграх', (50, 20, 110), (200, 40, 110), deco_igry),
    'chto-budet': ('Что будет, если…', '25 вопросов: наука в быту и в космосе', (20, 60, 140), (90, 170, 220), deco_chto),
    'kto-lishniy': ('Кто лишний?', '25 задач на логику', (190, 90, 20), (230, 170, 40), deco_lishniy),
}
PICS = {'kto-lishniy': {10: pic_arrows, 22: pic_dots, 23: pic_stars, 24: pic_dot_squares}}


def main():
    out = sys.argv[1]
    for key, (title, sub, c1, c2, deco) in COVERS.items():
        folder = os.path.join(out, key)
        os.makedirs(folder, exist_ok=True)
        credits = {}
        cover(title, sub, c1, c2, deco).save(os.path.join(folder, 'cover.jpg'), quality=88)
        credits['cover.jpg'] = {'own': True, 'author': 'сайт', 'license': 'авторский рисунок'}
        for num, fn in PICS.get(key, {}).items():
            name = 'q%02d.jpg' % num
            fn().save(os.path.join(folder, name), quality=90)
            credits[name] = {'own': True, 'author': 'сайт', 'license': 'авторский рисунок'}
        json.dump(credits, open(os.path.join(folder, 'credits.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(key, sorted(credits))


if __name__ == '__main__':
    main()
