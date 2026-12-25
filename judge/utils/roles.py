"""Levels of accounts: user, teacher (no admin), superuser (limited admin) and developer (everything).

Developers are the accounts named in settings.OLYMP_DEVELOPERS (samat1 and admin312). The badge
Profile.is_developer only shows a mark and gives no rights. A developer account can't be renamed, lose its rights
or be deleted by anybody (judge/signals_roles.py); only developers see AI keys, private messages, user files,
system settings and the activity log in the admin.
"""
from django.conf import settings

DEFAULT_DEVELOPERS = ('samat1', 'admin312')

USER, TEACHER, SUPERUSER, DEVELOPER = 'user', 'teacher', 'superuser', 'developer'


def developer_names():
    return {name.lower() for name in getattr(settings, 'OLYMP_DEVELOPERS', DEFAULT_DEVELOPERS)}


def is_developer_name(username):
    return (username or '').lower() in developer_names()


def is_developer(user):
    return bool(user is not None and getattr(user, 'is_authenticated', False) and user.is_active and
                is_developer_name(user.username))


def level(user):
    if is_developer(user):
        return DEVELOPER
    if user.is_superuser or user.is_staff:
        return SUPERUSER
    profile = getattr(user, 'profile', None)
    if profile is not None and profile.is_teacher:
        return TEACHER
    return USER


def developer_profiles():
    from judge.models import Profile
    return Profile.objects.filter(user__username__in=developer_names()) if developer_names() else Profile.objects.none()


def can_impersonate(request):
    """Only the developers may sign in as somebody else; superusers may not."""
    return is_developer(request.user)


def impersonable_users(request):
    """Nobody but a developer may act as a developer."""
    from django.contrib.auth.models import User
    users = User.objects.order_by('pk')
    if is_developer(request.user):
        return users
    return users.exclude(username__in=developer_names())
