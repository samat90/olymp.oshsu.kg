"""What lies in MEDIA_ROOT: size and number of files per folder, and files no record points to.

Read only: nothing is moved or deleted. Folders whose files are linked from texts (martor pictures, problem
pictures, textbooks) are measured but not checked for orphans.

    python manage.py media_report [--list]
"""
import os

from django.conf import settings
from django.core.management.base import BaseCommand

from judge.models import Course, CourseBlock, CourseMaterial, CourseWork, Profile, Quiz
from judge.models.quiz import Option, Question

# Folder -> the (model, field) pairs that may name a file in it.
OWNERS = {
    'avatars': ((Profile, 'avatar'),),
    'quiz': ((Quiz, 'cover'), (Question, 'image'), (Option, 'image')),
    'courses/covers': ((Course, 'cover'),),
    'courses/images': ((CourseBlock, 'image'),),
    'courses/files': ((CourseBlock, 'file'),),
    'courses/work': ((CourseWork, 'file'),),
    'courses/materials': ((CourseMaterial, 'file'),),
}


def folder_of(name):
    parts = name.split('/')
    if len(parts) > 3 and parts[0] == 'courses' and parts[2] == 'materials':
        return 'courses/materials'
    if len(parts) > 2 and parts[0] == 'courses':
        return '/'.join(parts[:2])
    return parts[0] if len(parts) > 1 else '.'


def referenced():
    names = set()
    for pairs in OWNERS.values():
        for model, field in pairs:
            names.update(model.objects.exclude(**{field: ''}).values_list(field, flat=True))
    names.discard(None)
    return names


def scan(root):
    """{folder: {'files', 'bytes', 'orphans': [names]}}."""
    used = referenced()
    result = {}
    for path, _dirs, files in os.walk(root):
        for filename in files:
            full = os.path.join(path, filename)
            name = os.path.relpath(full, root).replace(os.sep, '/')
            folder = folder_of(name)
            row = result.setdefault(folder, {'files': 0, 'bytes': 0, 'orphans': []})
            row['files'] += 1
            row['bytes'] += os.path.getsize(full)
            if folder in OWNERS and name not in used:
                row['orphans'].append(name)
    return result


class Command(BaseCommand):
    help = 'Report the size of media folders and files no database record uses (nothing is changed).'

    def add_arguments(self, parser):
        parser.add_argument('--list', action='store_true', help='print the unused files')

    def handle(self, *args, **options):
        result = scan(settings.MEDIA_ROOT)
        for folder, row in sorted(result.items()):
            self.stdout.write('%-20s %6d files %9.1f MB, unused: %d' % (
                folder, row['files'], row['bytes'] / 1048576, len(row['orphans'])))
            if options['list']:
                for name in sorted(row['orphans']):
                    self.stdout.write('    ' + name)
