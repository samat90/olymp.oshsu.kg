"""Pictures of the quiz for informatics teachers (uchitelya), drawn by hand; no picture shows an answer.

Writes uchitelya/qNN.png and puts their names into uchitelya/quiz.json.
Needs Playwright with Chromium and the DejaVu fonts: python3 src/build_uchitelya.py <quizzes folder>
"""
import json
import math
import os
import sys

sys.dont_write_bytecode = True

from pics import (  # noqa: E402
    BLUE, GREEN, INK, ORANGE, RED, arrow, circle, line, path, poly, rect, svg, text,
)

MONO = 'DejaVu Sans Mono'
WHITE = '#ffffff'


def window(x, y, w, h, title):
    return (rect(x, y, w, h, fill='#0f172a', stroke='#334155', sw=4, rx=16) +
            circle(x + 28, y + 26, 8, fill='#ef4444', stroke='none') +
            circle(x + 54, y + 26, 8, fill='#facc15', stroke='none') +
            circle(x + 80, y + 26, 8, fill='#22c55e', stroke='none') +
            text(x + w / 2, y + 34, title, 20, '#94a3b8', family=MONO) +
            line(x, y + 52, x + w, y + 52, '#334155', 3))


def letters():
    b = text(400, 90, 'Разминка', 34, '#92400e', weight='bold')
    colors = ('#fde68a', '#bfdbfe', '#bbf7d0', '#fecaca', '#ddd6fe', '#fed7aa')
    tilt = (-6, 4, -3, 6, -5, 3, -4, 5, -2, 6, -5)
    for i, ch in enumerate('ИНФОРМАТИКА'):
        x = 40 + i * 66
        y = 180 + (18 if i % 2 else 0)
        b += '<g transform="rotate(%d %d %d)">' % (tilt[i], x + 30, y + 40)
        b += rect(x, y, 60, 80, fill=colors[i % len(colors)], stroke=INK, sw=3, rx=10)
        b += text(x + 30, y + 56, ch, 42, INK, weight='bold') + '</g>'
    b += text(400, 380, 'гласные  или  согласные?', 30, INK)
    return svg(b, '#fffbeb')


def memory_chip():
    b = ''
    for i in range(9):
        y = 100 + i * 31
        b += line(190, y, 245, y, '#94a3b8', 10) + line(555, y, 610, y, '#94a3b8', 10)
    b += rect(240, 70, 320, 310, fill='#1e293b', stroke='#475569', sw=6, rx=18)
    b += circle(278, 108, 10, fill='#475569', stroke='none')
    b += text(400, 225, '1024', 82, WHITE, weight='bold', family=MONO)
    b += text(400, 290, 'байта', 40, '#93c5fd')
    b += text(700, 245, '?', 110, ORANGE, weight='bold') + text(100, 245, '?', 110, ORANGE, weight='bold')
    return svg(b, '#e2e8f0')


def python_console():
    b = window(110, 60, 580, 330, 'main.py')
    b += text(160, 190, '>>> run main.py', 32, '#4ade80', 'start', family=MONO)
    b += text(160, 260, '? ? ?', 56, '#facc15', 'start', weight='bold', family=MONO)
    b += rect(160, 300, 20, 40, fill='#e2e8f0', stroke='none', sw=0)
    return svg(b, '#dbeafe')


def loop():
    b = path('M 400 75 A 150 150 0 1 1 270 150', stroke='#2563eb', sw=26)
    b += poly([(228, 205), (240, 105), (316, 150)], fill='#2563eb', stroke='#2563eb', sw=2)
    b += text(400, 215, 'for', 70, INK, weight='bold', family=MONO)
    b += text(400, 275, 'range( )', 38, '#475569', family=MONO)
    b += text(670, 140, 'i = ?', 44, ORANGE, weight='bold', family=MONO)
    b += text(125, 380, 'Мадина', 30, '#475569')
    return svg(b, '#f0fdf4')


def five_switches():
    b = text(400, 90, '5 бит', 52, WHITE, weight='bold')
    for i, on in enumerate((1, 0, 1, 1, 0)):
        x = 90 + i * 135
        b += rect(x, 140, 80, 180, fill='#334155', stroke='#94a3b8', sw=4, rx=40)
        b += circle(x + 40, 180 if on else 280, 30, fill='#22c55e' if on else '#cbd5e1', stroke=WHITE, sw=4)
        b += text(x + 40, 375, str(on), 44, '#facc15', weight='bold', family=MONO)
    return svg(b, '#1e293b')


def unit_stairs():
    b = ''
    colors = ('#bae6fd', '#7dd3fc', '#38bdf8', '#0ea5e9', '#0284c7')
    for i, color in enumerate(colors):
        h = 60 + i * 60
        x = 75 + i * 132
        b += rect(x, 400 - h, 118, h, fill=color, stroke='#075985', sw=4, rx=8)
        b += text(x + 59, 400 - h / 2 + 18, '?', 52, WHITE, weight='bold')
    b += arrow(80, 285, 450, 105, ORANGE, 8, 28)
    b += text(200, 75, 'от меньшего', 30, INK) + text(200, 115, 'к большему', 30, INK)
    return svg(b, '#f8fafc')


def gear(cx, cy, r, teeth, color):
    points = []
    for i in range(teeth * 4):
        a = 2 * math.pi * i / (teeth * 4)
        radius = r if i % 4 in (1, 2) else r * 0.82
        points.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    return (poly(points, fill=color, stroke='#451a03', sw=4) +
            circle(cx, cy, r * 0.42, fill='#fef3c7', stroke='#451a03', sw=4) +
            circle(cx, cy, r * 0.12, fill='#451a03', stroke='none'))


def engine_and_card():
    b = gear(180, 215, 130, 16, '#d97706') + gear(318, 318, 78, 10, '#b45309') + gear(305, 115, 62, 8, '#f59e0b')
    b += poly([(450, 130), (730, 130), (730, 300), (420, 300), (420, 160)], fill='#fef9c3', stroke='#854d0e', sw=4)
    holes = ('1011001011', '0100110100', '1101001001', '0010110110', '1001001101')
    for r, row in enumerate(holes):
        for c, bit in enumerate(row):
            b += rect(447 + c * 27, 155 + r * 27, 12, 18, fill='#451a03' if bit == '1' else 'none',
                      stroke='#d6d3d1', sw=1, rx=2)
    b += text(575, 355, 'аналитическая машина', 26, '#451a03') + text(575, 392, '1840-е годы', 26, '#92400e')
    b += text(575, 90, 'первая программа', 32, '#451a03', weight='bold')
    return svg(b, '#fef3c7')


def code_editor():
    b = window(110, 55, 580, 345, 'какой это язык?')
    colors = ('#60a5fa', '#f472b6', '#4ade80', '#facc15', '#a78bfa')
    rows = ((0, (90, 150)), (1, (130, 80, 100)), (2, (210,)), (2, (70, 180)), (1, (160, 90)), (0, (60,)))
    for i, (indent, words) in enumerate(rows):
        x = 150 + indent * 50
        for j, width in enumerate(words):
            b += rect(x, 138 + i * 40, width, 18, fill=colors[(i + j) % len(colors)], stroke='none', sw=0, rx=9)
            x += width + 18
    b += text(615, 345, '{ }', 56, '#94a3b8', weight='bold', family=MONO)
    return svg(b, '#ede9fe')


def relay_and_moth():
    b = rect(70, 300, 660, 70, fill='#57534e', stroke='#292524', sw=5, rx=10)
    for x in (140, 580):
        b += rect(x, 170, 80, 130, fill='#b45309', stroke='#451a03', sw=4, rx=8)
        for k in range(8):
            b += line(x, 184 + k * 15, x + 80, 190 + k * 15, '#fbbf24', 5)
    b += line(220, 205, 365, 245, '#a8a29e', 12) + line(580, 205, 435, 245, '#a8a29e', 12)
    # the moth stuck between the contacts
    b += path('M 396 235 C 300 110 245 175 300 235 C 270 280 345 300 396 255 Z', fill='#d6d3d1', stroke='#57534e', sw=4)
    b += path('M 404 235 C 500 110 555 175 500 235 C 530 280 455 300 404 255 Z', fill='#d6d3d1', stroke='#57534e', sw=4)
    b += '<ellipse cx="400" cy="245" rx="14" ry="48" fill="#78716c" stroke="#44403c" stroke-width="4"/>'
    b += path('M 394 200 Q 375 160 352 158 M 406 200 Q 425 160 448 158', stroke='#44403c', sw=4)
    for x in (320, 480):
        b += circle(x, 205, 13, fill='#a8a29e', stroke='#57534e', sw=3)
    b += text(400, 80, '1947 год', 48, '#1c1917', weight='bold')
    b += text(400, 420, 'реле компьютера', 28, '#44403c')
    return svg(b, '#f5f5f4')


def university():
    hills = 'M 0 330 L 130 175 L 190 235 L 260 120 L 345 250 L 420 200 L 560 330 Z'
    b = path(hills, fill='#a8a29e', stroke='none', sw=0)
    b += rect(0, 360, 800, 90, fill='#86efac', stroke='none', sw=0)
    b += rect(330, 205, 400, 175, fill='#fef9c3', stroke='#854d0e', sw=4)
    b += poly([(310, 205), (530, 105), (750, 205)], fill='#f59e0b', stroke='#854d0e', sw=4)
    b += text(530, 180, 'ОшГУ', 36, INK, weight='bold')
    for i in range(6):
        b += rect(352 + i * 68, 218, 22, 150, fill=WHITE, stroke='#854d0e', sw=3)
    b += rect(310, 368, 440, 22, fill='#d6d3d1', stroke='#854d0e', sw=3)
    b += rect(45, 40, 190, 130, fill=WHITE, stroke=INK, sw=4, rx=12) + rect(45, 40, 190, 36, fill=RED, stroke=INK, sw=4)
    b += text(140, 142, '????', 48, INK, weight='bold', family=MONO)
    return svg(b, '#bae6fd')


def venn():
    b = rect(50, 75, 700, 345, fill=WHITE, stroke='#475569', sw=4, rx=18)
    b += text(400, 50, '30 учеников', 38, INK, weight='bold')
    b += ('<circle cx="305" cy="245" r="150" fill="#3b82f6" fill-opacity="0.28" stroke="%s" stroke-width="5"/>' % BLUE +
          '<circle cx="495" cy="245" r="150" fill="#22c55e" fill-opacity="0.28" stroke="%s" stroke-width="5"/>' % GREEN)
    b += text(240, 235, 'Python', 34, INK, weight='bold') + text(240, 280, 'всего 18', 26, INK)
    b += text(560, 235, 'C++', 34, INK, weight='bold') + text(560, 280, 'всего 15', 26, INK)
    b += text(400, 235, 'оба', 28, INK) + text(400, 285, '6', 46, INK, weight='bold')
    b += text(690, 395, '?', 64, ORANGE, weight='bold') + text(125, 395, 'ни одного', 24, '#334155')
    return svg(b, '#f1f5f9')


PICTURES = (letters, memory_chip, python_console, loop, five_switches, unit_stairs, engine_and_card, code_editor,
            relay_and_moth, university, venn)


def main(root):
    from playwright.sync_api import sync_playwright

    folder = os.path.join(root, 'uchitelya')
    path_json = os.path.join(folder, 'quiz.json')
    with open(path_json, encoding='utf-8') as f:
        quiz = json.load(f)
    assert len(quiz['questions']) == len(PICTURES), 'one picture for every question'
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 800, 'height': 450}, device_scale_factor=1.5)
        for number, (question, draw) in enumerate(zip(quiz['questions'], PICTURES), 1):
            name = 'q%02d.png' % number
            page.set_content('<style>body{margin:0}svg{display:block}</style>' + draw())
            page.screenshot(path=os.path.join(folder, name))
            question['image'] = name
        browser.close()
    with open(path_json, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(quiz, f, ensure_ascii=False, separators=(',', ':'))


if __name__ == '__main__':
    main(sys.argv[1])
