"""Signing in with Google (and the other social-auth services) in addition to the username and password."""
import re
from operator import itemgetter
from urllib.parse import quote

from django import forms
from django.conf import settings
from django.contrib.auth.models import User
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _, gettext_lazy
from requests import HTTPError
from social_core.backends.github import GithubOAuth2
from social_core.backends.google import GoogleOAuth2 as BaseGoogleOAuth2
from social_core.exceptions import AuthException, InvalidEmail, SocialAuthBaseException
from social_core.pipeline.partial import partial
from social_django.middleware import SocialAuthExceptionMiddleware as OldSocialAuthExceptionMiddleware

from judge.models import Language, Profile
from judge.utils import site_secrets
from judge.utils.reserved_names import is_reserved


class GoogleOAuth2(BaseGoogleOAuth2):
    """Google sign-in with the keys from the administrator's page and an https address to come back to."""

    def get_key_and_secret(self):
        return site_secrets.google_keys()

    def get_redirect_uri(self, state=None):
        uri = super().get_redirect_uri(state)
        # Behind the university proxy the request may look like plain http; Google accepts the https address only.
        public = settings.OLYMP_PUBLIC_URL or ''
        if public.startswith('https://') and uri.startswith('http://%s/' % public[len('https://'):].strip('/')):
            uri = 'https://' + uri[len('http://'):]
        return uri


class GitHubSecureEmailOAuth2(GithubOAuth2):
    name = 'github-secure'

    def user_data(self, access_token, *args, **kwargs):
        data = self._user_data(access_token)
        try:
            emails = self._user_data(access_token, '/emails')
        except (HTTPError, ValueError, TypeError):
            emails = []

        emails = [(e.get('email'), e.get('primary'), 0) for e in emails if isinstance(e, dict) and e.get('verified')]
        emails.sort(key=itemgetter(1), reverse=True)
        emails = list(map(itemgetter(0), emails))

        if emails:
            data['email'] = emails[0]
        else:
            data['email'] = None

        return data


def slugify_username(username, renotword=re.compile(r'[^\w]')):
    return renotword.sub('', username.replace('-', '_'))


def verify_email(backend, details, response=None, *args, **kwargs):
    if not details['email']:
        raise InvalidEmail(backend)
    if backend.name == 'google-oauth2' and str((response or {}).get('email_verified')).lower() != 'true':
        raise InvalidEmail(backend)


def block_email_takeover(backend, details, user=None, *args, **kwargs):
    """No automatic linking by email.

    The site does not check the addresses people type, so an account with this address may belong to somebody
    else (who would then share it with the real owner of the address). The owner proves the account is theirs by
    signing in with the password, or by resetting it through this address, and connects Google in the profile.
    """
    if user is None and User.objects.filter(email__iexact=details['email']).exists():
        raise AuthException(backend, _('Аккаунт с этой почтой уже есть. Войдите по логину и паролю (или восстановите '
                                       'пароль по этой почте) и нажмите «Подключить Google» в профиле.'))


class UsernameForm(forms.Form):
    username = forms.RegexField(regex=r'^\w+$', max_length=30, label=gettext_lazy('Username'),
                                error_messages={'invalid': gettext_lazy('A username must contain letters, '
                                                                        'numbers, or underscores.')})

    def clean_username(self):
        if User.objects.filter(username__iexact=self.cleaned_data['username']).exists() or \
                is_reserved(self.cleaned_data['username']):
            raise forms.ValidationError(_('Этот логин уже занят.'))
        return self.cleaned_data['username']


@partial
def choose_username(backend, user, username=None, *args, **kwargs):
    if not user:
        if not settings.REGISTRATION_OPEN:
            raise AuthException(backend, _('Регистрация сейчас закрыта.'))
        request = backend.strategy.request
        if request.POST:
            form = UsernameForm(request.POST)
            if form.is_valid():
                return {'username': form.cleaned_data['username']}
        else:
            form = UsernameForm(initial={'username': username})
        return render(request, 'registration/username_select.html', {
            'title': _('Выберите логин'), 'form': form,
        })


def make_profile(backend, user, is_new=False, *args, **kwargs):
    if is_new:
        Profile.objects.get_or_create(user=user, defaults={'language': Language.get_default_language()})


class SocialAuthExceptionMiddleware(OldSocialAuthExceptionMiddleware):
    def process_exception(self, request, exception):
        if isinstance(exception, SocialAuthBaseException):
            return HttpResponseRedirect('%s?message=%s' % (reverse('social_auth_error'),
                                                           quote(self.get_message(request, exception))))
