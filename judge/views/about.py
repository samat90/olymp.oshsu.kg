"""«О платформе» page."""
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _


def about(request):
    return render(request, 'about.html', {'title': _('О платформе')})
