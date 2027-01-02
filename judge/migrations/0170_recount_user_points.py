from django.core.cache import cache
from django.db import migrations


# Profile columns added by later migrations: the real model is used here, so they must not be read.
DEFER_LATER = ('is_developer', 'birth_date', 'city', 'country', 'institution', 'grade', 'faculty',
               'phone', 'whatsapp', 'telegram', 'instagram', 'vk', 'github', 'codeforces', 'website', 'privacy',
               'teacher_rights', 'tour_version', 'notify_sounds',
               )


def recount(apps, schema_editor):
    """Every user's points and solved count are recounted from their submissions (some totals were stale)."""
    from judge.models import Profile

    for profile in Profile.objects.filter(submission__isnull=False).distinct().defer('is_teacher', *DEFER_LATER) \
            .iterator():
        profile._updating_stats_only = True
        profile.calculate_points()
        cache.delete('user_complete:%d' % profile.id)
        cache.delete('user_attempted:%d' % profile.id)


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0169_all_problems_100_points'),
    ]

    operations = [
        migrations.RunPython(recount, migrations.RunPython.noop, elidable=True),
    ]
