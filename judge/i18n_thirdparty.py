"""Names from third-party apps, shown in the admin in the selected language.

These apps give their app, model and field names as plain English strings, so the admin showed
them in English whatever language was selected. Here the same English text is wrapped in
gettext_lazy; the Russian and Kyrgyz versions are in our catalogs. The English text stays the
same, so makemigrations, which runs without translations, sees no change.
"""
from django.apps import apps
from django.db import models
from django.utils.text import capfirst
from django.utils import translation
from django.utils.translation import gettext, gettext_lazy

APPS = ('social_django', 'impersonate', 'registration', 'reversion')
# 'Impersonate' is already the text of the button, so the section gets its own name.
APP_NAMES = {'impersonate': gettext_lazy('Impersonation')}


def _lazy(text):
    # The untranslated text: plain strings, gettext_lazy() and the automatic "<name>s" plural.
    with translation.override(None):
        return gettext_lazy(str(text))


def _default_str(self):
    return '%s #%s' % (capfirst(self._meta.verbose_name), self.pk)


def translate_names():
    translate_permissions()
    # Our models without their own text were shown as "Ticket object (1)", always in English.
    judge = apps.get_app_config('judge')
    # The same name as the section on the admin's main page, also in the list of rights.
    judge.verbose_name = gettext_lazy('Соревнования и задачи')
    for model in judge.get_models():
        if model.__str__ is models.Model.__str__:
            model.__str__ = _default_str

    for label in APPS:
        try:
            config = apps.get_app_config(label)
        except LookupError:
            continue
        config.verbose_name = APP_NAMES.get(label) or _lazy(config.verbose_name)
        for model in config.get_models():
            opts = model._meta
            opts.verbose_name = _lazy(opts.verbose_name)
            opts.verbose_name_plural = _lazy(opts.verbose_name_plural)
            for field in opts.get_fields():
                if getattr(field, 'verbose_name', None) is not None:
                    field.verbose_name = _lazy(field.verbose_name)

    try:
        from impersonate import admin as impersonate_admin
    except ImportError:
        return

    impersonate_admin.SessionStateFilter.title = gettext_lazy('session state')
    impersonate_admin.ImpersonatorFilter.title = gettext_lazy('impersonator')
    impersonate_admin.SessionStateFilter.lookups = lambda self, request, model_admin: (
        ('incomplete', gettext_lazy('Incomplete')),
        ('complete', gettext_lazy('Complete')),
    )
    log_admin = impersonate_admin.ImpersonationLogAdmin
    log_admin._impersonator.short_description = gettext_lazy('impersonator')
    log_admin._impersonating.short_description = gettext_lazy('impersonating')


PERMISSION_ACTIONS = {
    'add': gettext_lazy('Добавление: %s'),
    'change': gettext_lazy('Изменение: %s'),
    'delete': gettext_lazy('Удаление: %s'),
    'view': gettext_lazy('Просмотр: %s'),
}


def permission_label(perm):
    """The permission as it reads in the selected language.

    The database keeps the name as it was written when the permission was made ("Can add
    Уведомление"), so the name is built again from the model's name in the current language.
    """
    model = perm.content_type.model_class()
    action, _sep, model_name = perm.codename.partition('_')
    if model is not None and action in PERMISSION_ACTIONS and model_name == model._meta.model_name:
        name = PERMISSION_ACTIONS[action] % model._meta.verbose_name
    else:
        name = gettext(perm.name)
    return '%s | %s' % (perm.content_type, name)


def live_permissions(queryset):
    """Rights of models that still exist: rights of removed models have no name to show."""
    from django.contrib.contenttypes.models import ContentType
    gone = [ct.pk for ct in ContentType.objects.all() if ct.model_class() is None]
    return queryset.exclude(content_type__in=gone)


def translate_permissions():
    from django.contrib.auth.models import Permission
    Permission.__str__ = permission_label
