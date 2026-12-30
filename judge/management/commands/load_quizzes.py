"""Add the ready-made public quizzes (<key>/quiz.json in the unpacked content or scripts/content/quizzes/) to the site.

Purely additive: a quiz whose link key already exists (even deleted by its author) is skipped,
nothing is ever changed or removed. Runs after every deploy (scripts/deploy.sh).
"""
import json
import os

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from judge.models import Profile, Quiz, QuizOption, QuizQuestion
from judge.utils import ai_pool, quiz_images
from judge.utils.quiz_import import QuestionError, clean_question, problems

DEFAULT_DIR = os.path.join(settings.BASE_DIR, 'scripts', 'content', 'quizzes')


def upload(folder, name):
    with open(os.path.join(folder, name), 'rb') as f:
        return SimpleUploadedFile(name, f.read())


class Command(BaseCommand):
    help = 'Add the ready-made quizzes (only those not on the site yet).'

    def add_arguments(self, parser):
        parser.add_argument('--dir', help='one folder of quizzes (default: the unpacked content and %s)' %
                            DEFAULT_DIR)
        parser.add_argument('--author', default='', help="the site's owner by default")

    def handle(self, *args, **options):
        roots = [options['dir']] if options['dir'] else [
            os.path.join(getattr(settings, 'OLYMP_CONTENT_PRIVATE', ''), 'quizzes'), DEFAULT_DIR]
        folders = {}
        for root in roots:
            if os.path.isdir(root):
                for name in os.listdir(root):
                    if os.path.isfile(os.path.join(root, name, 'quiz.json')):
                        folders.setdefault(name, os.path.join(root, name))
        if not folders:
            self.stdout.write('Quizzes: none in %s' % ', '.join(roots))
            return
        name = options['author'] or next(iter(ai_pool.site_owner_names()), '')
        author = Profile.objects.filter(user__username=name).first() if name else None
        if author is None:
            self.stdout.write('Quizzes: no user %s, skipped' % (name or '-'))
            return
        for name in sorted(folders):
            folder = folders[name]
            path = os.path.join(folder, 'quiz.json')
            with open(path, encoding='utf-8') as f:
                spec = json.load(f)
            if Quiz.objects.filter(key=spec['key']).exists():
                continue
            with transaction.atomic():
                quiz = self.create(spec, folder, author)
            self.stdout.write('Quizzes: added «%s» (/quiz/%s/, %d questions)' %
                              (quiz.title, quiz.key, quiz.questions.count()))

    def create(self, spec, folder, author):
        quiz = Quiz.objects.create(author=author, title=spec['title'][:120], description=spec.get('description', ''),
                                   subject=spec.get('subject', '')[:60], theme=spec.get('theme', 'steppe'),
                                   access=Quiz.PUBLIC, key=spec['key'])
        if spec.get('cover'):
            quiz_images.store(quiz, 'cover', upload(folder, spec['cover']))
        for order, raw in enumerate(spec['questions']):
            try:
                fields, options = clean_question(raw)
            except QuestionError as e:
                raise CommandError('%s, question %d: %s' % (spec['key'], order + 1, e))
            found = problems(fields, options, bool(raw.get('image')))
            if found:
                raise CommandError('%s, question %d: %s' % (spec['key'], order + 1, '; '.join(found)))
            question = QuizQuestion.objects.create(quiz=quiz, order=order, **fields)
            if raw.get('image'):
                quiz_images.store(question, 'image', upload(folder, raw['image']))
            QuizOption.objects.bulk_create([
                QuizOption(question=question, order=i, text=o['text'], is_correct=o['is_correct'])
                for i, o in enumerate(options)])
        return quiz
