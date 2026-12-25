"""Pictures for the ready-made quiz for informatics teachers, already on the site without them.

load_quizzes never changes a quiz that exists, so they are added here, once. Only a question that still has
its original text and has no picture or video gets one; nothing is replaced or removed. On a new site the
quiz does not exist yet: load_quizzes adds it with its pictures.
"""
import json
import os

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import migrations

KEY = 'uchitelya'


def add_pictures(apps, schema_editor):
    from judge.utils import quiz_images

    quiz = apps.get_model('judge', 'Quiz').objects.filter(key=KEY, is_deleted=False).first()
    if quiz is None:
        return
    folder = os.path.join(settings.BASE_DIR, 'scripts', 'content', 'quizzes', KEY)
    if not os.path.isfile(os.path.join(folder, 'quiz.json')):
        return
    with open(os.path.join(folder, 'quiz.json'), encoding='utf-8') as f:
        pictures = {raw['text']: raw['image'] for raw in json.load(f)['questions'] if raw.get('image')}
    questions = apps.get_model('judge', 'Question').objects.filter(quiz=quiz, image='', youtube_id='')
    for question in questions:
        name = pictures.get(question.text)
        if name:
            with open(os.path.join(folder, name), 'rb') as f:
                quiz_images.store(question, 'image', SimpleUploadedFile(name, f.read()))


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0201_ort_bank'),
    ]

    operations = [
        migrations.RunPython(add_pictures, migrations.RunPython.noop),
    ]
