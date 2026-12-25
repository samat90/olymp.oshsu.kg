from django.db import migrations

from judge.utils.option_order import block_orders

# Explanations that named options by their place («третий вариант»): the places change below.
EXPLANATIONS = ()  # the texts were fixed on the site; the loaders bring the fixed texts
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
