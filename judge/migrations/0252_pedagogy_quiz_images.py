import os
import secrets

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import migrations

# Pictures of the quiz «Окуучуну түшүнүү: педагогика жана психология» for the questions that had none.
QUIZ_KEY = '1pgfekqp'
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pedagogy_quiz_images')
COVER = 'cover.jpg'
# A piece of the question text → picture file.
PICTURES = (
    ('«Жакынкы өнүгүү зонасы» түшүнүгүн ким киргизген', 'scholar.jpg'),
    ('Пиаженин когнитивдик өнүгүү баскычтарын', 'growth.jpg'),
    ('нерв системасынын касиеттери менен', 'nerve.jpg'),
    ('Гарднер өз теориясында', 'many.jpg'),
    ('«күйүп кетүүсүнүн» белгиси', 'battery.jpg'),
    ('Уясында эмнени көрсө', 'nest.jpg'),
    ('Миң уккандан бир', 'eye.jpg'),
)


def store(filename, folder=FOLDER):
    with open(os.path.join(folder, filename), 'rb') as f:
        data = f.read()
    ext = os.path.splitext(filename)[1]
    return default_storage.save('quiz/%s%s' % (secrets.token_hex(10), ext), ContentFile(data))


def add_pictures(apps, schema_editor, folder=FOLDER):
    """Put a picture into every listed question that has none; pictures already there are kept."""
    Quiz = apps.get_model('judge', 'Quiz')
    Question = apps.get_model('judge', 'Question')
    quiz = Quiz.objects.filter(key=QUIZ_KEY).first()
    if quiz is None or not os.path.isdir(folder):
        return
    added = 0
    if not quiz.cover:
        Quiz.objects.filter(pk=quiz.pk).update(cover=store(COVER, folder))
        added += 1
    for piece, filename in PICTURES:
        for question in Question.objects.filter(quiz=quiz, text__contains=piece):
            if question.image:
                continue
            Question.objects.filter(pk=question.pk).update(image=store(filename, folder))
            added += 1
    print('  quiz pictures added: %d' % added)


class Migration(migrations.Migration):
    dependencies = [('judge', '0251_top_problem_translations')]
    operations = [migrations.RunPython(add_pictures, migrations.RunPython.noop)]
