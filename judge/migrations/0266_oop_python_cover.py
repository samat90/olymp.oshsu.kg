import os
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import migrations

# Cover of the ready-made course «Программирование 2: ООП на Python».
COURSE_KEY = 'oop-python'
PICTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'oop_python_cover', 'cover.jpg')


def add_cover(apps, schema_editor):
    """Give the course its cover; a cover already set by the teacher is kept."""
    Course = apps.get_model('judge', 'Course')
    course = Course.objects.filter(key=COURSE_KEY).first()
    if course is None or course.cover or not os.path.exists(PICTURE):
        return
    with open(PICTURE, 'rb') as f:
        name = default_storage.save('courses/covers/%s.jpg' % uuid.uuid4().hex, ContentFile(f.read()))
    Course.objects.filter(pk=course.pk).update(cover=name)


class Migration(migrations.Migration):
    dependencies = [('judge', '0265_course_project_topics')]
    operations = [migrations.RunPython(add_cover, migrations.RunPython.noop)]
