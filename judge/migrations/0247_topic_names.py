from django.db import migrations, models

# Kyrgyz and English names of the topics (problem types) and categories (problem groups), by key.
TOPICS = {
    'Реализация': ('Ишке ашыруу', 'Implementation'),
    'Математика': ('Математика', 'Math'),
    'Теория чисел': ('Сандар теориясы', 'Number theory'),
    'Комбинаторика': ('Комбинаторика', 'Combinatorics'),
    'Геометрия': ('Геометрия', 'Geometry'),
    'Строки': ('Саптар', 'Strings'),
    'Массивы': ('Массивдер', 'Arrays'),
    'Сортировка': ('Сорттоо', 'Sorting'),
    'Двоичный поиск': ('Бинардык издөө', 'Binary search'),
    'Жадные': ('Ач көз алгоритмдер', 'Greedy algorithms'),
    'DP': ('Динамикалык программалоо', 'Dynamic programming'),
    'Графы': ('Графтар', 'Graphs'),
    'Структуры данных': ('Маалымат структуралары', 'Data structures'),
    'Теория игр': ('Оюндар теориясы', 'Game theory'),
    'Обход графа': ('Графты айланып өтүү (BFS, DFS)', 'BFS and DFS'),
    'Кратчайшие пути': ('Эң кыска жолдор', 'Shortest paths'),
    'Деревья': ('Дарактар', 'Trees'),
    'Два указателя': ('Эки көрсөткүч', 'Two pointers'),
    'Префиксные суммы': ('Префикстик суммалар', 'Prefix sums'),
    'Перебор': ('Толук иргөө жана рекурсия', 'Brute force and recursion'),
    'Битовые операции': ('Биттик операциялар', 'Bitwise operations'),
    'Стек и очередь': ('Стек жана кезек', 'Stack and queue'),
    'Хеши строк': ('Саптарды хештөө', 'String hashing'),
    'Моделирование': ('Моделдөө', 'Simulation'),
    'Конструктив': ('Конструктивдүү маселелер', 'Constructive problems'),
}

CATEGORIES = {
    'training': ('Машыгуу маселелери', 'Training problems'),
    'olympiad': ('Мелдештик маселелер', 'Contest problems'),
}


def fill(apps, schema_editor):
    """Fills only empty names, so names typed in the admin stay."""
    for model, names in (('ProblemType', TOPICS), ('ProblemGroup', CATEGORIES)):
        for row in apps.get_model('judge', model).objects.filter(name__in=names):
            ky, en = names[row.name]
            row.full_name_ky = row.full_name_ky or ky
            row.full_name_en = row.full_name_en or en
            row.save(update_fields=['full_name_ky', 'full_name_en'])


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0246_site_look'),
    ]

    operations = [
        migrations.AddField(
            model_name='problemgroup',
            name='full_name_en',
            field=models.CharField(blank=True, max_length=100, verbose_name='Название на английском'),
        ),
        migrations.AddField(
            model_name='problemgroup',
            name='full_name_ky',
            field=models.CharField(blank=True, max_length=100, verbose_name='Название на кыргызском'),
        ),
        migrations.AddField(
            model_name='problemtype',
            name='full_name_en',
            field=models.CharField(blank=True, max_length=100, verbose_name='Название на английском'),
        ),
        migrations.AddField(
            model_name='problemtype',
            name='full_name_ky',
            field=models.CharField(blank=True, max_length=100, verbose_name='Название на кыргызском'),
        ),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
