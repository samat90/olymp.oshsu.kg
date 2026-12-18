from django.db import migrations

from judge.utils.option_order import block_orders

# Explanations that named options by their place («третий вариант»): the places change below.
EXPLANATIONS = (
    ('Первая возвращает адрес локальной переменной, которая уничтожается при выходе из функции.',
     'Функция с `return &x;` возвращает адрес локальной переменной, которая уничтожается при выходе из функции.'),
    ('В первых двух вариантах один из множителей становится `long long` до умножения. В последних двух `a * b` считается в `int` первым.',
     'В `1LL * a * b` и `(long long)a * b` один из множителей становится `long long` до умножения. В `a * b * 1LL` и `long long s = a * b;` произведение `a * b` считается в `int` первым.'),
    ('Второе условие — отрицание «x вне отрезка». Третье всегда истинно, четвёртое тоже истинно для любого x.',
     '`!(x < 10 || x > 20)` — отрицание «x вне отрезка». `10 <= x <= 20` всегда истинно, `x >= 10 || x <= 20` тоже истинно для любого x.'),
    ('Цифры-символы имеют коды 48–57. Третий вариант сравнивает с числами 0–9, четвёртый не принимает `0` и пропускает буквы.',
     "Цифры-символы имеют коды 48–57. `c >= 0 && c <= 9` сравнивает с числами 0–9, `c - '0' > 0` не принимает `0` и пропускает буквы."),
    ('Только первое условие монотонно: если за T успели, то и за большее время успеют. «Ровно k» может быть истинно на коротком куске и ложно вокруг.',
     'Монотонно только условие «не меньше k изделий»: если за T успели, то и за большее время успеют. «Ровно k» может быть истинно на коротком куске и ложно вокруг.'),
    ('Первые две функции выпуклы и имеют единственный минимум. Синус и косинус на длинном промежутке имеют несколько минимумов, и тернарный поиск может найти не тот.',
     '(x − 5)² и сумма модулей выпуклы и имеют единственный минимум. Синус и косинус на длинном промежутке имеют несколько минимумов, и тернарный поиск может найти не тот.'),
    ('В третьей задаче условие не наследуется подотрезками: нужны префиксные суммы и `map`.',
     'В задаче про сумму ровно 0 условие не наследуется подотрезками: нужны префиксные суммы и `map`.'),
    ('Это сравнение отношений t/w без деления. Последний вариант нестрогий и к тому же теряет точность.',
     'Это сравнение отношений t/w без деления. Сравнение через `double` и `<=` нестрогое и к тому же теряет точность.'),
    ('У степени двойки ровно одна единица, `x & (x - 1)` её убирает. Во втором варианте без скобок сначала выполняется `==`.',
     'У степени двойки ровно одна единица, `x & (x - 1)` её убирает. В `x & (x - 1) == 0` без скобок сначала выполняется `==`.'),
    ('Нужно, чтобы само умножение шло в `long long`. В третьем варианте приводится уже переполненный результат.',
     'Нужно, чтобы само умножение шло в `long long`. В `(long long)(a * b)` приводится уже переполненный результат.'),
    ('В третьем случае хватает остатков, в четвёртом — `long long`. Первые два требуют точного результата из сотен цифр.',
     'Для 100! mod (10⁹ + 7) хватает остатков, для произведения чисел до 10⁹ — `long long`. Полный вывод 100! и сложение 500-значных чисел требуют точного результата из сотен цифр.'),
    ('Фиксированный последний элемент позволяет проверить условие aⱼ < aᵢ при переходе. Третий вариант — это массив d из быстрого алгоритма.',
     'Фиксированный последний элемент позволяет проверить условие aⱼ < aᵢ при переходе. Наименьший последний элемент для каждой длины — это массив d из быстрого алгоритма.'),
    ('В обоих отмеченных порядках к моменту вычисления dp[l][r] все вложенные отрезки готовы. Третий порядок читает dp[l + 1][…] раньше, чем оно посчитано.',
     'По возрастанию длины и при l от n − 1 вниз к моменту вычисления dp[l][r] все вложенные отрезки готовы. При l от 0 вверх dp[l + 1][…] читается раньше, чем оно посчитано.'),
    ('Многоистоковый BFS обходит поле один раз, 10⁶ клеток. Остальные варианты дают порядка 10¹⁰ операций. (Третий вариант даже верен при отсутствии стен, но слишком медленный.)',
     'Многоистоковый BFS обходит поле один раз, 10⁶ клеток. Остальные варианты дают порядка 10¹⁰ операций. (Перебор всех колодцев для каждой клетки даже верен при отсутствии стен, но слишком медленный.)'),
    ('Цепочка — дерево, где у всех степени не больше 2, поэтому третье утверждение неверно.',
     'Цепочка — дерево, где у всех степени не больше 2, поэтому утверждение про вершину степени не меньше 3 неверно.'),
)
QUIZ_KEYS = ('1pgfekqp',)   # the pedagogy seminar quiz: most right answers stood second


def reorder(questions, option_model):
    """Spread the right answers of one test over the places; the options keep their ids, so attempts still match."""
    items, rows = [], []
    for question in questions:
        options = list(question.options.order_by('order', 'id'))
        rows.append(options)
        items.append((question.type, question.text, [o.text for o in options],
                      {i for i, o in enumerate(options) if o.is_correct}))
    changed = []
    for options, order in zip(rows, block_orders(items)):
        if order is None:
            continue
        for place, index in enumerate(order):
            option = options[index]
            if option.order != place:
                option.order = place
                changed.append(option)
    option_model.objects.bulk_update(changed, ['order'], batch_size=500)
    return len(changed)


def forwards(apps, schema_editor):
    CourseBlock = apps.get_model('judge', 'CourseBlock')
    CourseOption = apps.get_model('judge', 'CourseOption')
    CourseQuestion = apps.get_model('judge', 'CourseQuestion')
    Quiz = apps.get_model('judge', 'Quiz')
    QuizOption = apps.get_model('judge', 'Option')
    for old, new in EXPLANATIONS:
        CourseQuestion.objects.filter(explanation=old).update(explanation=new)
    for block in CourseBlock.objects.filter(type='test').order_by('id').iterator():
        reorder(list(block.questions.order_by('order', 'id')), CourseOption)
    for quiz in Quiz.objects.filter(key__in=QUIZ_KEYS):
        reorder(list(quiz.questions.filter(type__in=('single', 'multi')).order_by('order', 'id')), QuizOption)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0252_pedagogy_quiz_images'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
