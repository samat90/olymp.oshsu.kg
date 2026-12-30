# coding=utf-8
from django import forms
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import get_default_password_validators
from django.db import transaction
from django.forms import ChoiceField, ModelChoiceField
from django.shortcuts import render
from django.utils.translation import gettext, gettext_lazy as _, ngettext
from registration.backends.default.views import (ActivationView as OldActivationView,
                                                 RegistrationView as OldRegistrationView)
from registration.forms import RegistrationForm
from sortedm2m.forms import SortedMultipleChoiceField

from judge.models import Language, Organization, Profile, TIMEZONE
from judge.utils.mail import validate_email_domain
from judge.utils import captcha as captcha_check
from judge.utils.reserved_names import is_reserved
from judge.utils.subscription import Subscription, newsletter_id
from judge.widgets import Select2MultipleWidget, Select2Widget


class CustomRegistrationForm(RegistrationForm):
    username = forms.RegexField(regex=r'^\w+$', max_length=30, label=_('Username'),
                                error_messages={'invalid': _('A username must contain letters, '
                                                             'numbers, or underscores.')})
    timezone = ChoiceField(label=_('Timezone'), choices=TIMEZONE,
                           widget=Select2Widget(attrs={'style': 'width:100%'}))
    language = ModelChoiceField(queryset=Language.objects.all(), label=_('Preferred language'), empty_label=None,
                                widget=Select2Widget(attrs={'style': 'width:100%'}))
    organizations = SortedMultipleChoiceField(queryset=Organization.objects.filter(is_open=True)
                                              .exclude(kind__in=Organization.INSTITUTION_KINDS),
                                              label=_('Organizations'), required=False,
                                              widget=Select2MultipleWidget(attrs={'style': 'width:100%'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.fields['organizations'].queryset.exists():
            self.fields.pop('organizations')
        self.captcha_challenge = captcha_check.issue()
        self.captcha_salt = None

    def clean_username(self):
        clean = getattr(super(), 'clean_username', None)
        username = clean() if clean else self.cleaned_data.get('username')
        if is_reserved(username):
            raise forms.ValidationError(User._meta.get_field('username').error_messages['unique'], code='unique')
        return username

    def clean_captcha(self):
        value = self.cleaned_data.get('captcha', '')
        self.captcha_salt = captcha_check.check(value)
        if self.captcha_salt is None:
            raise forms.ValidationError(gettext('Confirm that you are not a robot.'), code='captcha')
        return value

    def clean_homepage(self):
        if self.cleaned_data.get('homepage'):
            raise forms.ValidationError(gettext('Confirm that you are not a robot.'), code='captcha')
        return ''

    def clean(self):
        cleaned = super().clean()
        # A solved task counts once, and only when everything else is right: a typo elsewhere keeps the tick.
        if not self.errors and self.captcha_salt and not captcha_check.use(self.captcha_salt):
            self.add_error('captcha', forms.ValidationError(gettext('Confirm that you are not a robot.'),
                                                           code='captcha'))
        return cleaned

    if newsletter_id is not None:
        newsletter = forms.BooleanField(label=_('Subscribe to newsletter?'), initial=True, required=False)

    # «Я не робот» (judge/utils/captcha.py): the page fills it in; a field people never see must stay empty.
    captcha = forms.CharField(required=False, widget=forms.HiddenInput)
    homepage = forms.CharField(required=False, label='', widget=forms.TextInput(
        attrs={'tabindex': '-1', 'autocomplete': 'off'}))

    # OshSU: only the username and the password are required.
    email = forms.EmailField(label=_('Email'), required=False)

    def clean_email(self):
        if not self.cleaned_data.get('email'):
            return ''
        if User.objects.filter(email__iexact=self.cleaned_data['email']).exists():
            raise forms.ValidationError(gettext('The email address "%s" is already taken. Only one registration '
                                                'is allowed per address.') % self.cleaned_data['email'])
        validate_email_domain(self.cleaned_data['email'])
        return self.cleaned_data['email']

    def clean_organizations(self):
        organizations = self.cleaned_data.get('organizations') or []
        max_orgs = settings.DMOJ_USER_MAX_ORGANIZATION_COUNT
        if len(organizations) > max_orgs:
            raise forms.ValidationError(ngettext('You may not be part of more than {count} public organization.',
                                                 'You may not be part of more than {count} public organizations.',
                                                 max_orgs).format(count=max_orgs))
        return self.cleaned_data['organizations']


class RegistrationView(OldRegistrationView):
    # Accounts are activated immediately; registration must not depend on SMTP.
    SEND_ACTIVATION_EMAIL = False
    title = _('Register')
    form_class = CustomRegistrationForm
    template_name = 'registration/registration_form.html'

    def get_context_data(self, **kwargs):
        if 'title' not in kwargs:
            kwargs['title'] = self.title
        kwargs['TIMEZONE_MAP'] = settings.TIMEZONE_MAP
        kwargs['password_validators'] = get_default_password_validators()
        kwargs['tos_url'] = settings.TERMS_OF_SERVICE_URL
        return super(RegistrationView, self).get_context_data(**kwargs)

    @transaction.atomic
    def register(self, form):
        user = super(RegistrationView, self).register(form)
        # OshSU: активируем сразу без email-подтверждения (пока SMTP не настроен).
        if not user.is_active:
            user.is_active = True
            user.save(update_fields=['is_active'])
        profile, _ = Profile.objects.get_or_create(user=user, defaults={
            'language': Language.get_default_language(),
        })

        cleaned_data = form.cleaned_data
        profile.timezone = cleaned_data['timezone']
        profile.language = cleaned_data['language']
        profile.organizations.add(*cleaned_data.get('organizations') or [])
        profile.save()

        if newsletter_id is not None and cleaned_data['newsletter']:
            Subscription(user=user, newsletter_id=newsletter_id, subscribed=True).save()
        return user

    def get_initial(self, *args, **kwargs):
        initial = super(RegistrationView, self).get_initial(*args, **kwargs)
        initial['timezone'] = settings.DEFAULT_USER_TIME_ZONE
        initial['language'] = Language.get_default_language()
        return initial

    def get_success_url(self, user=None):
        # После регистрации сразу на страницу логина (email-подтверждение отключено).
        from django.urls import reverse
        return reverse('auth_login')


class ActivationView(OldActivationView):
    title = _('Activation Key Invalid')
    template_name = 'registration/activate.html'

    def get_context_data(self, **kwargs):
        if 'title' not in kwargs:
            kwargs['title'] = self.title
        return super(ActivationView, self).get_context_data(**kwargs)


def social_auth_error(request):
    return render(request, 'generic-message.html', {
        'title': gettext('Authentication failure'),
        'message': request.GET.get('message'),
    })
