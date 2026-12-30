"""Forms that give no marks and show no result never wait for checking: answers sent before this rule
(judge.utils.exams.reviews_open) leave «На проверке». Only the flags change, the answers stay as they are."""
from django.db import migrations


def release(apps, schema_editor):
    Exam = apps.get_model('judge', 'Exam')
    ExamAnswer = apps.get_model('judge', 'ExamAnswer')
    ExamAttempt = apps.get_model('judge', 'ExamAttempt')
    for exam in Exam.objects.all().only('id', 'settings'):
        cfg = exam.settings or {}
        if cfg.get('graded', True) or cfg.get('show_result', 'score') != 'none':
            continue
        ExamAnswer.objects.filter(attempt__exam_id=exam.id, needs_review=True).update(needs_review=False)
        ExamAttempt.objects.filter(exam_id=exam.id, status='checking').update(status='checked')


class Migration(migrations.Migration):
    dependencies = [
        ('judge', '0268_forms_section'),
    ]

    operations = [
        migrations.RunPython(release, migrations.RunPython.noop),
    ]
