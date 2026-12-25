/* PyLand: ready programs for the workshop, on turtle and tkinter. */
(function (root) {
    'use strict';

    var EXAMPLES = [
        {title: 'Звезда', code: [
            'import turtle',
            '',
            't = turtle.Turtle()',
            't.color("red", "yellow")',
            't.begin_fill()',
            'for i in range(5):',
            '    t.forward(200)',
            '    t.right(144)',
            't.end_fill()',
            'turtle.done()'
        ]},
        {title: 'Спираль', code: [
            'import turtle',
            '',
            't = turtle.Turtle()',
            't.speed(0)',
            'turtle.bgcolor("black")',
            'colors = ["red", "orange", "yellow", "green", "deepskyblue", "violet"]',
            'for i in range(120):',
            '    t.pencolor(colors[i % 6])',
            '    t.forward(i * 3)',
            '    t.left(59)',
            'turtle.done()'
        ]},
        {title: 'Цветок', code: [
            'import turtle',
            '',
            't = turtle.Turtle()',
            't.speed(10)',
            't.color("purple", "pink")',
            'for i in range(12):',
            '    t.begin_fill()',
            '    t.circle(60)',
            '    t.end_fill()',
            '    t.left(30)',
            't.hideturtle()',
            'turtle.done()'
        ]},
        {title: 'Черепаха на стрелках', code: [
            'import turtle',
            '',
            't = turtle.Turtle()',
            't.shape("turtle")',
            't.color("green")',
            't.speed(6)',
            '',
            'def up():',
            '    t.setheading(90)',
            '    t.forward(30)',
            '',
            'def down():',
            '    t.setheading(270)',
            '    t.forward(30)',
            '',
            'def left():',
            '    t.setheading(180)',
            '    t.forward(30)',
            '',
            'def right():',
            '    t.setheading(0)',
            '    t.forward(30)',
            '',
            'screen = turtle.Screen()',
            'screen.onkey(up, "Up")',
            'screen.onkey(down, "Down")',
            'screen.onkey(left, "Left")',
            'screen.onkey(right, "Right")',
            'screen.onscreenclick(t.goto)',
            'screen.listen()',
            'turtle.done()'
        ]},
        {title: 'Счётчик', code: [
            'import tkinter as tk',
            '',
            'count = 0',
            '',
            'def click():',
            '    global count',
            '    count += 1',
            '    label.config(text=f"Нажато: {count}")',
            '',
            'root = tk.Tk()',
            'root.title("Счётчик")',
            'label = tk.Label(root, text="Нажато: 0", font=("Arial", 16))',
            'label.pack(pady=10)',
            'button = tk.Button(root, text="Нажми", command=click)',
            'button.pack(pady=10)',
            'root.mainloop()'
        ]},
        {title: 'Приветствие', code: [
            'import tkinter as tk',
            '',
            'def hello():',
            '    name = entry.get()',
            '    label.config(text=f"Салам, {name}!")',
            '',
            'root = tk.Tk()',
            'root.title("Привет")',
            'ask = tk.Label(root, text="Как тебя зовут?")',
            'ask.pack(pady=5)',
            'entry = tk.Entry(root)',
            'entry.pack(padx=10)',
            'ok = tk.Button(root, text="OK", command=hello)',
            'ok.pack(pady=5)',
            'label = tk.Label(root, text="", fg="green", font=("Arial", 14))',
            'label.pack(pady=5)',
            'root.mainloop()'
        ]},
        {title: 'Домик на холсте', code: [
            'import tkinter as tk',
            '',
            'root = tk.Tk()',
            'root.title("Домик")',
            'canvas = tk.Canvas(root, width=300, height=220, bg="lightblue")',
            'canvas.pack()',
            'canvas.create_rectangle(0, 180, 300, 220, fill="green", outline="")',
            'canvas.create_rectangle(90, 100, 210, 180, fill="tan")',
            'canvas.create_polygon(80, 100, 150, 40, 220, 100, fill="brown")',
            'canvas.create_rectangle(135, 135, 165, 180, fill="sienna")',
            'canvas.create_oval(240, 20, 280, 60, fill="yellow", outline="")',
            'root.mainloop()'
        ]}
    ].map(function (e) { return {title: e.title, code: e.code.join('\n') + '\n'}; });

    var api = {EXAMPLES: EXAMPLES};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else {
        root.PyLand = root.PyLand || {};
        root.PyLand.examples = api;
    }
})(this);
