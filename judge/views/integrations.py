"""Administrator page "Mail, Google and AI": the mail server, the keys for signing in with Google and the keys of
the language models. All of them go to the secrets file (judge/utils/site_secrets.py), never to the database."""
from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.core.mail import EmailMessage
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables

from judge.utils import site_secrets

GOOGLE_REDIRECT_URI = 'https://olymp.oshsu.kg/complete/google-oauth2/'
SECRET_FIELDS = ('email_password', 'google_client_secret') + site_secrets.AI_KEYS


def secret_field(label):
    return forms.CharField(label=label, required=False, strip=True, widget=forms.PasswordInput(
        attrs={'autocomplete': 'new-password', 'size': 50}))


def text_field(label, **kwargs):
    return forms.CharField(label=label, required=False, widget=forms.TextInput(attrs={'size': 50}), **kwargs)


class MailForm(forms.Form):
    email_host = text_field(gettext_lazy('Почтовый сервер (SMTP)'),
                            help_text=gettext_lazy('Например mail.oshsu.kg. Пусто — почта выключена.'))
    email_security = forms.ChoiceField(label=gettext_lazy('Шифрование'), choices=[
        ('ssl', 'SSL (465)'), ('starttls', 'STARTTLS (587)'), ('none', gettext_lazy('Без шифрования (25)'))])
    email_port = forms.IntegerField(label=gettext_lazy('Порт'), required=False, min_value=1, max_value=65535,
                                    help_text=gettext_lazy('Пусто — обычный порт для выбранного шифрования.'))
    email_user = text_field(gettext_lazy('Логин'))
    email_password = secret_field(gettext_lazy('Пароль'))
    email_from = forms.EmailField(label=gettext_lazy('Адрес отправителя'), required=False,
                                  help_text=gettext_lazy('Пусто — тот же, что логин.'),
                                  widget=forms.EmailInput(attrs={'size': 50}))

    def clean(self):
        data = super().clean()
        if data.get('email_security') == 'none' and data.get('email_user'):
            raise forms.ValidationError(_('Пароль нельзя отправлять без шифрования: выберите SSL или STARTTLS.'))
        return data


class GoogleForm(forms.Form):
    google_client_id = text_field(gettext_lazy('Client ID'))
    google_client_secret = secret_field(gettext_lazy('Client secret'))


class AIForm(forms.Form):
    ai_gemini_key = secret_field(gettext_lazy('Google Gemini API key'))
    ai_groq_key = secret_field(gettext_lazy('Groq API key'))
    ai_proxy = secret_field(gettext_lazy('Прокси для запросов к ИИ'))


class TestForm(forms.Form):
    recipient = forms.EmailField(label=gettext_lazy('Куда отправить'), widget=forms.EmailInput(attrs={'size': 40}))


FORMS = {'mail': MailForm, 'google': GoogleForm, 'ai': AIForm}


def stored_form(cls, stored):
    initial = {name: stored.get(name, '') for name in cls.base_fields if name not in SECRET_FIELDS}
    if cls is MailForm:
        initial['email_security'] = stored.get('email_security') or 'ssl'
    return cls(initial=initial)


@sensitive_variables()
def store(request, form):
    stored = site_secrets.load()
    for name, value in form.cleaned_data.items():
        if name in SECRET_FIELDS and not value and not request.POST.get('forget_' + name):
            continue  # an empty field keeps the saved secret
        stored[name] = value
    site_secrets.save(stored)


@sensitive_variables()
def send_test(request, recipient):
    try:
        EmailMessage(_('Проверка почты сайта'), _('Это тестовое письмо с сайта. Если вы его видите, почта работает.'),
                     None, [recipient]).send(fail_silently=False)
    except Exception as error:  # the administrator needs to see whatever the mail server answered
        messages.error(request, _('Письмо не отправлено: %s') % str(error)[:500])
    else:
        messages.success(request, _('Письмо отправлено на %s.') % recipient)


@sensitive_post_parameters(*SECRET_FIELDS)
@staff_member_required
def integrations(request):
    if not request.user.is_superuser:
        raise PermissionDenied()
    bound = {}
    if request.method == 'POST':
        action = request.POST.get('action')
        if action in FORMS:
            form = FORMS[action](request.POST)
            if form.is_valid():
                try:
                    store(request, form)
                except OSError as error:
                    messages.error(request, _('Не удалось сохранить файл настроек: %s') % error)
                else:
                    messages.success(request, _('Сохранено.'))
                return redirect(request.path)
            bound[action] = form
        elif action == 'test':
            form = TestForm(request.POST)
            if not site_secrets.mail_ready():
                messages.error(request, _('Сначала заполните и сохраните почтовый сервер.'))
                return redirect(request.path)
            if form.is_valid():
                send_test(request, form.cleaned_data['recipient'])
                return redirect(request.path)
            bound['test'] = form

    stored = site_secrets.load()
    return render(request, 'admin/integrations.html', {
        'title': _('Почта, Google и ИИ'),
        'mail_form': bound.get('mail') or stored_form(MailForm, stored),
        'google_form': bound.get('google') or stored_form(GoogleForm, stored),
        'ai_form': bound.get('ai') or AIForm(),
        'ai_saved': [(name, AIForm.base_fields[name].label) for name in site_secrets.AI_KEYS if stored.get(name)],
        'test_form': bound.get('test') or TestForm(initial={'recipient': request.user.email}),
        'has_password': bool(stored.get('email_password')),
        'has_secret': bool(stored.get('google_client_secret')),
        'mail_ready': site_secrets.mail_ready(),
        'google_ready': site_secrets.google_ready(),
        'redirect_uri': GOOGLE_REDIRECT_URI,
    })
