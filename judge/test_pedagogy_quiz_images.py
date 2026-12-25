import importlib
import os
import shutil
import tempfile

from django.apps import apps
from django.test import TestCase, override_settings
from PIL import Image

from judge.models import Quiz, QuizQuestion
from judge.models.tests.util import create_user, needs_files

migration = importlib.import_module('judge.migrations.0252_pedagogy_quiz_images')


@needs_files('judge/migrations/pedagogy_quiz_images')
class PedagogyQuizImagesTest(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        settings = override_settings(MEDIA_ROOT=self.media)
        settings.enable()
        self.addCleanup(settings.disable)
        author = create_user(username='pedagog').profile
        self.quiz = Quiz.objects.create(author=author, title='Окуучуну түшүнүү', key=migration.QUIZ_KEY)
        self.questions = [
            QuizQuestion.objects.create(quiz=self.quiz, order=i, text=piece + ' ?')
            for i, (piece, _name) in enumerate(migration.PICTURES)
        ]
        self.plain = QuizQuestion.objects.create(quiz=self.quiz, order=50, text='Башка суроо')

    def test_pictures_are_added(self):
        migration.add_pictures(apps, None)
        for question in self.questions:
            question.refresh_from_db()
            self.assertTrue(question.image.name.startswith('quiz/'), question.text)
            self.assertTrue(os.path.exists(question.image.path))
        self.plain.refresh_from_db()
        self.assertFalse(self.plain.image)
        self.quiz.refresh_from_db()
        self.assertTrue(self.quiz.cover.name.startswith('quiz/'))

    def test_existing_pictures_are_kept_and_rerun_adds_nothing(self):
        QuizQuestion.objects.filter(pk=self.questions[0].pk).update(image='quiz/own.jpg')
        Quiz.objects.filter(pk=self.quiz.pk).update(cover='quiz/own-cover.jpg')
        migration.add_pictures(apps, None)
        first = {q.pk: q.image.name for q in QuizQuestion.objects.filter(quiz=self.quiz)}
        self.assertEqual(first[self.questions[0].pk], 'quiz/own.jpg')
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.cover.name, 'quiz/own-cover.jpg')
        migration.add_pictures(apps, None)
        second = {q.pk: q.image.name for q in QuizQuestion.objects.filter(quiz=self.quiz)}
        self.assertEqual(first, second)
        self.assertEqual(len(os.listdir(os.path.join(self.media, 'quiz'))), len(migration.PICTURES) - 1)

    def test_no_quiz_no_change(self):
        Quiz.objects.filter(pk=self.quiz.pk).update(key='other')
        migration.add_pictures(apps, None)
        self.assertFalse(QuizQuestion.objects.exclude(image='').exists())

    def test_files(self):
        names = [migration.COVER] + [name for _piece, name in migration.PICTURES]
        for name in names:
            path = os.path.join(migration.FOLDER, name)
            self.assertLessEqual(os.path.getsize(path), 100 * 1024, name)
            with Image.open(path) as image:
                self.assertEqual(image.format, 'JPEG', name)
                self.assertLessEqual(max(image.size), 1280, name)
