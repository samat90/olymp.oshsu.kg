"""Short notices after an action. base.html shows Django messages as toasts."""
from django.contrib import messages
from django.utils.translation import gettext as _


def saved(request, text=None):
    messages.success(request, text or _('Changes saved'))


def deleted(request, text=None):
    messages.success(request, text or _('Deleted'))
