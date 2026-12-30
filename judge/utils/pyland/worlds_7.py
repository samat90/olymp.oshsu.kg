"""World 7: tuples, input(), dictionaries, sets, classes and errors."""
from .make import level, world

WORLDS = [
    world(7, ('Данные и классы', 'Маалыматтар жана класстар'),
          ('Кортежи, словари, множества, class, try', 'Кортеждер, сөздүктөр, көптүктөр, class, try'),
          '#5b5bd6', 'fa-cubes'),
]


def given(*sets):
    return [{'vars': values} for values in sets]


LEVELS = [
    level('7-1', ('Координаты', 'Координаттар'),
          ('Флаг в клетке target = (x, y). Распакуй кортеж и дойди: x шагов вправо, потом y вниз.',
           'Желек target = (x, y) уячасында. Кортежди ачып жет: x кадам оңго, анан y ылдый.'),
          [('Распаковка: x, y = target', 'Ачуу: x, y = target'),
           ('Потом move(x), turn_right(), move(y).', 'Анан move(x), turn_right(), move(y).')],
          'x, y = target\nmove(x)\nturn_right()\nmove(y)', ['flag'],
          variants=[{'map': ['S.....', '......', '....F.'], 'vars': {'target': [4, 2]}},
                    {'map': ['S....', '.....', '.....', '..F..'], 'vars': {'target': [2, 3]}}],
          blocks=['unpack', 'go', 'right'], view='both', require=['tuple']),
    level('7-2', ('Калькулятор', 'Калькулятор'),
          ('Прочитай два числа через input() и выведи их сумму.',
           'input() аркылуу эки санды окуп, алардын суммасын чыгар.'),
          [('input() даёт строку. Число из неё: int(input())',
            'input() сап берет. Андан сан: int(input())')],
          'a = int(input())\nb = int(input())\nprint(a + b)', ['output'],
          variants=[{'input': ['3', '4']}, {'input': ['10', '-25']}, {'input': ['0', '0']}],
          blocks=['inputint', 'print'], view='both', require=['input']),
    level('7-3', ('Телефонная книга', 'Телефон китеби'),
          ('Даны списки names и phones. Сложи их в словарь и выведи телефон человека who.',
           'names жана phones тизмелери берилген. Аларды сөздүккө салып, who адамдын телефонун чыгар.'),
          [('zip соединяет два списка в пары, dict делает из пар словарь.',
            'zip эки тизмени жуп кылат, dict жуптардан сөздүк жасайт.'),
           ('book = dict(zip(names, phones))', 'book = dict(zip(names, phones))')],
          'book = dict(zip(names, phones))\nprint(book[who])', ['output'],
          variants=given({'names': ['Алия', 'Бек', 'Нурай'], 'phones': ['555-01', '555-02', '555-03'], 'who': 'Бек'},
                         {'names': ['Эрлан', 'Жибек'], 'phones': ['700-11', '700-22'], 'who': 'Жибек'}),
          view='code', require=['dict']),
    level('7-4', ('Гости', 'Коноктор'),
          ('В списке visits есть повторы. Сколько разных гостей пришло?',
           'visits тизмесинде кайталанган аттар бар. Канча башка конок келди?'),
          [('Множество хранит каждое значение один раз: set(visits)',
            'Көптүк ар бир маанини бир жолу сактайт: set(visits)')],
          'print(len(set(visits)))', ['output'],
          variants=given({'visits': ['Алия', 'Бек', 'Алия', 'Нурай', 'Бек']}, {'visits': ['Тимур', 'Тимур']},
                         {'visits': ['Айпери', 'Азамат', 'Мээрим']}),
          view='code', require=['set'], forbid=['count']),
    level('7-5', ('Общие друзья', 'Жалпы досторду'),
          ('Даны списки друзей a и b. Выведи общих друзей по алфавиту, каждого в своей строке.',
           'a жана b дос тизмелери берилген. Жалпы досторду алфавит боюнча, ар бирин өз сабына чыгар.'),
          [('Пересечение множеств: set(a) & set(b)', 'Көптүктөрдүн кесилиши: set(a) & set(b)'),
           ('sorted() расставит по алфавиту.', 'sorted() алфавит боюнча тизет.')],
          'for name in sorted(set(a) & set(b)):\n    print(name)', ['output'],
          variants=given({'a': ['Бек', 'Алия', 'Нурай', 'Эрлан'], 'b': ['Эрлан', 'Жибек', 'Алия']},
                         {'a': ['Тимур', 'Айпери'], 'b': ['Айпери', 'Тимур', 'Азамат']}),
          view='code', require=['set']),
    level('7-6', ('Первый класс', 'Биринчи класс'),
          ('Напиши класс Pet: __init__ запоминает имя, метод greet печатает: Я Мурка! Создай питомца для каждого имени из names.',
           'Pet классын жаз: __init__ атты эстеп калат, greet методу: Я Мурка! деп чыгарат. names тизмесиндеги ар бир ат үчүн үй жаныбарын түз.'),
          [('self это сам объект: self.name = name', 'self бул объекттин өзү: self.name = name'),
           ('Объект: pet = Pet(name), метод: pet.greet()', 'Объект: pet = Pet(name), метод: pet.greet()')],
          'class Pet:\n    def __init__(self, name):\n        self.name = name\n\n    def greet(self):\n'
          '        print(f"Я {self.name}!")\n\nfor name in names:\n    pet = Pet(name)\n    pet.greet()', ['output'],
          variants=given({'names': ['Мурка', 'Шарик']}, {'names': ['Барсик', 'Тузик', 'Кеша']}),
          blocks=['class', 'init', 'attr', 'method', 'fprint', 'forlist', 'object', 'callmethod'], view='both',
          require=['class']),
    level('7-7', ('Художники', 'Сүрөтчүлөр'),
          ('Класс Painter помнит свой цвет, его метод square(side) рисует квадрат этим цветом. Нарисуй красный квадрат 2 и синий квадрат 4.',
           'Painter классы өз түсүн эстейт, анын square(side) методу ошол түс менен чарчы тартат. Кызыл 2 жана көк 4 чарчы тарт.'),
          [('В __init__: self.paint = paint. В square: color(self.paint).',
            '__init__ ичинде: self.paint = paint. square ичинде: color(self.paint).'),
           ('red = Painter("red"), потом red.square(2).', 'red = Painter("red"), анан red.square(2).')],
          'class Painter:\n    def __init__(self, paint):\n        self.paint = paint\n\n    def square(self, side):\n'
          '        color(self.paint)\n        for i in range(4):\n            move(side)\n            turn_right()\n\n'
          'red = Painter("red")\nblue = Painter("blue")\nred.square(2)\nblue.square(4)', ['trail', 'colors'],
          {'pen': True, 'start': [2, 1]}, view='code', require=['class']),
    level('7-8', ('Кошелёк', 'Капчык'),
          ('Класс Wallet: деньги money сначала 0, метод add(n) прибавляет n. Если денег не хватит, печатает Мало денег и ничего не меняет. Проведи все суммы из ops и выведи money.',
           'Wallet классы: money акчасы алгач 0, add(n) методу n кошот. Акча жетпесе, Мало денег деп чыгарып, эч нерсени өзгөртпөйт. ops тизмесиндеги бардык сумманы өткөрүп, money чыгар.'),
          [('Метод меняет поле объекта: self.money += n', 'Метод объекттин талаасын өзгөртөт: self.money += n'),
           ('Не хватит, если self.money + n < 0.', 'self.money + n < 0 болсо, жетпейт.')],
          'class Wallet:\n    def __init__(self):\n        self.money = 0\n\n    def add(self, n):\n'
          '        if self.money + n < 0:\n            print("Мало денег")\n        else:\n            self.money += n\n\n'
          'w = Wallet()\nfor n in ops:\n    w.add(n)\nprint(w.money)', ['output'],
          variants=given({'ops': [100, -30, -80, 20]}, {'ops': [-5, 50]}, {'ops': [10, 20, -30]}),
          view='code', require=['class']),
    level('7-9', ('Наследование', 'Мурастоо'),
          ('Animal умеет speak: печатает имя и звук. Сделай Cat и Dog от Animal со своим sound(). В pets пары (вид, имя).',
           'Animal speak кыла алат: атын жана үнүн чыгарат. Animal классынан өз sound() методу бар Cat жана Dog жаса. pets ичинде (түрү, аты) жуптары.'),
          [('class Cat(Animal): берёт всё от Animal.', 'class Cat(Animal): Animal классынан баарын алат.'),
           ('Вывод: Мурка: мяу, Шарик: гав', 'Чыгаруу: Мурка: мяу, Шарик: гав')],
          'class Animal:\n    def __init__(self, name):\n        self.name = name\n\n    def speak(self):\n'
          '        print(f"{self.name}: {self.sound()}")\n\nclass Cat(Animal):\n    def sound(self):\n'
          '        return "мяу"\n\nclass Dog(Animal):\n    def sound(self):\n        return "гав"\n\n'
          'for kind, name in pets:\n    if kind == "cat":\n        Cat(name).speak()\n    else:\n'
          '        Dog(name).speak()', ['output'],
          variants=given({'pets': [['cat', 'Мурка'], ['dog', 'Шарик']]},
                         {'pets': [['dog', 'Тузик'], ['dog', 'Бобик'], ['cat', 'Барсик']]}),
          view='code', require=['class', 'inherit']),
    level('7-10', ('Ловец ошибок', 'Ката кармоочу'),
          ('В списке texts числа и слова. Сложи числа, а слова посчитай как ошибки. Выведи сумму, потом: ошибок: 2',
           'texts тизмесинде сандар жана сөздөр. Сандарды кош, сөздөрдү ката катары сана. Сумманы, анан: ошибок: 2 деп чыгар.'),
          [('int("кот") даёт ValueError. Поймай её: try / except ValueError:',
            'int("кот") ValueError берет. Аны карма: try / except ValueError:')],
          'total = 0\nbad = 0\nfor text in texts:\n    try:\n        total += int(text)\n    except ValueError:\n'
          '        bad += 1\nprint(total)\nprint("ошибок:", bad)', ['output'],
          variants=given({'texts': ['5', 'кот', '10', 'семь', '1']}, {'texts': ['3', '4']},
                         {'texts': ['ноль', '-8', '20']}),
          view='code', require=['try']),
]
