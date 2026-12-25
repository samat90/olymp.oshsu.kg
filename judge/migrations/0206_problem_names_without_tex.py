"""Three problem names held TeX ($d$, $k$), which titles never render: plain letters instead.

Only these exact names change; course blocks that copied a name follow it.
"""
from django.db import migrations

NAMES = {
    '001367': ('Разница ровно $d$', 'Разница ровно d'),
    '001372': ('$k$-я единица', 'k-я единица'),
    '001388': ('$k$-я разность', 'k-я разность'),
}


def rename(apps, schema_editor):
    Problem = apps.get_model('judge', 'Problem')
    CourseBlock = apps.get_model('judge', 'CourseBlock')
    for code, (old, new) in NAMES.items():
        Problem.objects.filter(code=code, name=old).update(name=new)
        CourseBlock.objects.filter(problem__code=code, title=old).update(title=new)


def restore(apps, schema_editor):
    Problem = apps.get_model('judge', 'Problem')
    CourseBlock = apps.get_model('judge', 'CourseBlock')
    for code, (old, new) in NAMES.items():
        Problem.objects.filter(code=code, name=new).update(name=old)
        CourseBlock.objects.filter(problem__code=code, title=new).update(title=old)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0205_teacher_requests'),
    ]

    operations = [
        migrations.RunPython(rename, restore),
    ]
