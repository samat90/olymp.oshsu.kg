import json
import os
import shutil
import tempfile
from importlib import import_module
from io import StringIO

from django.apps import apps
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings

from judge.management.commands.load_quizzes import DEFAULT_DIR
from judge.models import Quiz, QuizQuestion
from judge.models.tests.util import create_user
from judge.utils.quiz_scoring import build_key
from judge.models.tests.util import needs_files


@needs_files('scripts/content/quizzes')
class LoadQuizzesTest(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        media = override_settings(MEDIA_ROOT=self.media)
        media.enable()
        self.addCleanup(media.disable)

    def run_command(self, **kwargs):
        out = StringIO()
        call_command('load_quizzes', stdout=out, **kwargs)
        return out.getvalue()

    def test_no_author_does_nothing(self):
        self.assertIn('skipped', self.run_command(author='nobody-here'))
        self.assertFalse(Quiz.objects.exists())

    def test_loads_every_quiz_once_and_keeps_existing(self):
        create_user(username='samat1')
        expected = sorted(d for d in os.listdir(DEFAULT_DIR)
                          if os.path.isfile(os.path.join(DEFAULT_DIR, d, 'quiz.json')))
        self.assertGreaterEqual(len(expected), 9)
        self.run_command()
        self.assertEqual(sorted(Quiz.objects.values_list('key', flat=True)), expected)
        for quiz in Quiz.objects.all():
            self.assertEqual(quiz.access, Quiz.PUBLIC)
            self.assertTrue(quiz.cover)
            with open(os.path.join(DEFAULT_DIR, quiz.key, 'quiz.json'), encoding='utf-8') as f:
                self.assertEqual(quiz.questions.count(), len(json.load(f)['questions']), quiz.key)
        # A fresh test database has no table statistics, and the options join could get a plan that ran for
        # many minutes; analysing the tables first keeps it quick.
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('ANALYZE judge_option, judge_question, judge_quiz')
        for question in QuizQuestion.objects.prefetch_related('options'):
            key = build_key(question)
            if question.type in ('single', 'code', 'truefalse'):
                self.assertEqual(len(key['correct']), 1, question)
            if question.type == 'multi':
                self.assertTrue(key['correct'], question)
        # A quiz edited or deleted on the site is never touched again.
        quiz = Quiz.objects.get(key='fizika')
        quiz.title = 'Изменено'
        quiz.is_deleted = True
        quiz.save()
        questions = QuizQuestion.objects.count()
        self.assertNotIn('added', self.run_command())
        self.assertEqual(QuizQuestion.objects.count(), questions)
        self.assertEqual(Quiz.objects.get(key='fizika').title, 'Изменено')


@needs_files('scripts/content/quizzes')
class TeachersQuizPicturesTest(TestCase):
    """Migration 0202 gives pictures to the teachers' quiz that is already on a site."""

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        media = override_settings(MEDIA_ROOT=self.media)
        media.enable()
        self.addCleanup(media.disable)
        create_user(username='samat1')
        call_command('load_quizzes', stdout=StringIO())
        self.quiz = Quiz.objects.get(key='uchitelya')
        # As on the site before the pictures.
        self.quiz.questions.update(image='')
        self.add_pictures = import_module('judge.migrations.0202_uchitelya_pictures').add_pictures

    def test_adds_pictures_only_where_nothing_was_changed(self):
        own, edited, video = self.quiz.questions.order_by('order')[:3]
        QuizQuestion.objects.filter(pk=own.pk).update(image='quiz/own.jpg')
        QuizQuestion.objects.filter(pk=edited.pk).update(text='Другой вопрос')
        QuizQuestion.objects.filter(pk=video.pk).update(youtube_id='dQw4w9WgXcQ')
        self.add_pictures(apps, None)
        images = dict(self.quiz.questions.values_list('pk', 'image'))
        self.assertEqual(images.pop(own.pk), 'quiz/own.jpg')
        self.assertEqual(images.pop(edited.pk), '')
        self.assertEqual(images.pop(video.pk), '')
        self.assertEqual(len(images), 8)
        for name in images.values():
            self.assertTrue(os.path.isfile(os.path.join(self.media, name)), name)
        # A second run changes nothing.
        before = dict(self.quiz.questions.values_list('pk', 'image'))
        self.add_pictures(apps, None)
        self.assertEqual(dict(self.quiz.questions.values_list('pk', 'image')), before)

    def test_deleted_quiz_is_left_alone(self):
        Quiz.objects.filter(pk=self.quiz.pk).update(is_deleted=True)
        self.add_pictures(apps, None)
        self.assertFalse(self.quiz.questions.exclude(image='').exists())
