import json
from operator import attrgetter, itemgetter

import pyotp
import webauthn
from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db.models import Q
from django.forms import BooleanField, CharField, ChoiceField, Form, ModelForm, MultipleChoiceField
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _, ngettext_lazy

from judge.models import Contest, InstitutionRequest, Language, Organization, Problem, ProblemPointsVote, Profile, \
    Submission, WebAuthnCredential
from judge.utils.languages import FILE_LANGUAGES, MAX_PROJECT, MAX_SOURCE
from judge.utils import login_guard, profile_card, site_secrets
from judge.utils.client_ip import real_ip
from judge.utils.mail import validate_email_domain
from judge.utils.subscription import newsletter_id
from judge.widgets import AceWidget, HeavySelect2Widget, MartorWidget, Select2MultipleWidget, Select2Widget

TOTP_CODE_LENGTH = 6
TOO_MANY_ATTEMPTS = _('Too many failed attempts. Try again in 15 minutes.')

two_factor_validators_by_length = {
    TOTP_CODE_LENGTH: {
        'regex_validator': RegexValidator(
            f'^[0-9]{{{TOTP_CODE_LENGTH}}}$',
            format_lazy(ngettext_lazy('Two-factor authentication tokens must be {count} decimal digit.',
                                      'Two-factor authentication tokens must be {count} decimal digits.',
                                      TOTP_CODE_LENGTH), count=TOTP_CODE_LENGTH),
        ),
        'verify': lambda code, profile: not profile.check_totp_code(code),
        'err': _('Invalid two-factor authentication token.'),
    },
    16: {
        'regex_validator': RegexValidator('^[A-Z0-9]{16}$', _('Scratch codes must be 16 Base32 characters.')),
        'verify': lambda code, profile: code not in json.loads(profile.scratch_codes),
        'err': _('Invalid scratch code.'),
    },
}


QUESTIONNAIRE_TEXT = ('city', 'country', 'institution', 'grade', 'faculty')
QUESTIONNAIRE_HANDLES = tuple(profile_card.HANDLES)
QUESTIONNAIRE_LAYOUT = (
    ('name', ('last_name', 'first_name')), ('birth_date', ('birth_date',)),
    ('location', ('city', 'country')), ('education', ('institution', 'grade', 'faculty')),
    ('phone', ('phone',)), ('whatsapp', ('whatsapp',)), ('telegram', ('telegram',)),
    ('instagram', ('instagram',)), ('vk', ('vk',)), ('github', ('github',)),
    ('codeforces', ('codeforces',)), ('website', ('website',)),
)


class ProfileForm(ModelForm):
    if newsletter_id is not None:
        newsletter = forms.BooleanField(label=_('Subscribe to contest updates'), initial=False, required=False)
    test_site = forms.BooleanField(label=_('Enable experimental features'), initial=False, required=False)
    last_name = CharField(max_length=64, required=False, label=_('Фамилия'),
                          widget=forms.TextInput(attrs={'autocomplete': 'family-name'}))
    first_name = CharField(max_length=64, required=False, label=_('Имя'),
                           widget=forms.TextInput(attrs={'autocomplete': 'given-name'}))
    school = forms.ModelChoiceField(
        queryset=Organization.objects.filter(kind__in=Organization.INSTITUTION_KINDS), required=False,
        label=_('Школа, колледж или вуз'),
        widget=HeavySelect2Widget(data_view='institution_select2', attrs={
            'data-placeholder': _('Начните вводить: ОшГУ, школа 5, колледж…'), 'data-minimum-input-length': 1,
            'data-allow-clear': 'true', 'style': 'width:100%'}),
    )
    school_missing = BooleanField(required=False, label=_('Моей школы или вуза нет в списке'))
    school_kind = ChoiceField(choices=Organization.KIND_CHOICES[1:], required=False, initial='school',
                              label=_('Тип'))
    school_city = CharField(max_length=64, required=False, label=_('Город'))
    # Sent by the settings page; a form posted without it (an old page) keeps the typed name as it was.
    school_ui = BooleanField(required=False, initial=True, widget=forms.HiddenInput)
    pending_school_request = None

    class Meta:
        model = Profile
        fields = ['about', 'organizations', 'timezone', 'language', 'ace_theme', 'site_theme', 'user_script',
                  'birth_date', *QUESTIONNAIRE_TEXT, 'phone', 'whatsapp', *QUESTIONNAIRE_HANDLES, 'website']
        widgets = {
            'birth_date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'autocomplete': 'bday'}),
            'city': forms.TextInput(attrs={'autocomplete': 'address-level2'}),
            'country': forms.TextInput(attrs={'autocomplete': 'country-name'}),
            'phone': forms.TextInput(attrs={'type': 'tel', 'inputmode': 'tel', 'autocomplete': 'tel',
                                            'placeholder': '+996 700 123 456'}),
            'whatsapp': forms.TextInput(attrs={'type': 'tel', 'inputmode': 'tel', 'autocomplete': 'off',
                                               'placeholder': '+996 700 123 456'}),
            'website': forms.URLInput(attrs={'placeholder': 'https://'}),
            'timezone': Select2Widget(attrs={'style': 'width:200px'}),
            'language': Select2Widget(attrs={'style': 'width:200px'}),
            'ace_theme': Select2Widget(attrs={'style': 'width:200px'}),
            'site_theme': Select2Widget(attrs={'style': 'width:200px'}),
        }

        has_math_config = bool(settings.MATHOID_URL)
        if has_math_config:
            fields.append('math_engine')
            widgets['math_engine'] = Select2Widget(attrs={'style': 'width:200px'})

        widgets['about'] = MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('profile_preview')})

    def clean_telegram(self):
        return profile_card.clean_handle('telegram', self.cleaned_data.get('telegram') or '')

    def clean_instagram(self):
        return profile_card.clean_handle('instagram', self.cleaned_data.get('instagram') or '')

    def clean_vk(self):
        return profile_card.clean_handle('vk', self.cleaned_data.get('vk') or '')

    def clean_github(self):
        return profile_card.clean_handle('github', self.cleaned_data.get('github') or '')

    def clean_codeforces(self):
        return profile_card.clean_handle('codeforces', self.cleaned_data.get('codeforces') or '')

    def clean_phone(self):
        return profile_card.clean_phone(self.cleaned_data.get('phone') or '')

    def clean_whatsapp(self):
        return profile_card.clean_phone(self.cleaned_data.get('whatsapp') or '')

    def clean_website(self):
        value = self.cleaned_data.get('website') or ''
        if 'website' in self.changed_data and value and not self.instance.has_any_solves:
            # The same rule as for the self-description: no public links from accounts that solved nothing.
            raise ValidationError(_('Ссылку на сайт можно указать после первой решённой задачи.'))
        if value and not value.lower().startswith(('http://', 'https://')):
            raise ValidationError(_('Ссылка должна начинаться с http:// или https://'))
        return value

    def clean_birth_date(self):
        value = self.cleaned_data.get('birth_date')
        if value and not 1920 <= value.year or value and value > timezone.localdate():
            raise ValidationError(_('Проверьте дату рождения.'))
        return value

    def clean_about(self):
        if 'about' in self.changed_data and not self.instance.has_any_solves:
            raise ValidationError(_('You must solve at least one problem before you can update your profile.'))
        return self.cleaned_data['about']

    def clean(self):
        school = self.cleaned_data.get('school')
        if not self.cleaned_data.get('school_ui') and school is None:
            pass
        elif school is not None:
            # Picked from the list: the profile shows the name from the list.
            self.cleaned_data['school_missing'] = False
            self.cleaned_data['institution'] = school.name
        elif self.cleaned_data.get('school_missing'):
            name = ' '.join((self.cleaned_data.get('institution') or '').split())
            if len(name) < 3:
                self.add_error('institution', _('Напишите полное название школы, колледжа или вуза.'))
            self.cleaned_data['institution'] = name
        else:
            self.cleaned_data['institution'] = ''

        organizations = self.cleaned_data.get('organizations') or []
        max_orgs = settings.DMOJ_USER_MAX_ORGANIZATION_COUNT

        if sum(org.is_open and not org.is_institution for org in organizations) > max_orgs:
            raise ValidationError(ngettext_lazy('You may not be part of more than {count} public organization.',
                                                'You may not be part of more than {count} public organizations.',
                                                max_orgs).format(count=max_orgs))

        return self.cleaned_data

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super(ProfileForm, self).__init__(*args, **kwargs)
        if not user.has_perm('judge.edit_all_organization'):
            self.fields['organizations'].queryset = Organization.objects.filter(
                Q(is_open=True) | Q(id__in=user.profile.organizations.all()),
            )
        # Places of study are picked in the education part, not in the list of groups.
        self.fields['organizations'].queryset = self.fields['organizations'].queryset.exclude(
            kind__in=Organization.INSTITUTION_KINDS)
        if not self.fields['organizations'].queryset:
            self.fields.pop('organizations')
        self.fields['user_script'].widget = AceWidget(mode='javascript', theme=user.profile.resolved_ace_theme)
        self.user = user
        self.fields['last_name'].initial = user.last_name
        self.fields['first_name'].initial = user.first_name
        self.fields['institution'].label = _('Название')
        # A closed place of study is joined only through its admins; the one the user already has stays.
        self.fields['school'].queryset = self.fields['school'].queryset.filter(
            Q(is_open=True) | Q(id__in=user.profile.organizations.all()))
        self._init_school()
        for key in profile_card.KEYS:
            self.fields['show_' + key] = BooleanField(
                required=False, label=_('Видно всем'), initial=profile_card.is_public(self.instance, key),
            )

    def _init_school(self):
        profile = self.instance
        if not profile.pk:
            return
        school = profile.organizations.filter(kind__in=Organization.INSTITUTION_KINDS).first()
        if school is not None:
            self.fields['school'].initial = school.pk
            return
        request = profile.institution_requests.filter(status='pending').first()
        self.pending_school_request = request
        if request is not None or profile.institution:
            self.fields['school_missing'].initial = True
        if request is not None:
            self.fields['school_kind'].initial = request.kind
            self.fields['school_city'].initial = request.city

    def save_school(self):
        """Join the picked place of study, or keep a request for one that isn't in the list yet."""
        profile = self.instance
        school = self.cleaned_data.get('school')
        if not self.cleaned_data.get('school_ui') and school is None:
            return
        current = profile.organizations.filter(kind__in=Organization.INSTITUTION_KINDS)
        profile.organizations.remove(*current.exclude(pk=getattr(school, 'pk', None)))
        pending = profile.institution_requests.filter(status='pending')
        if school is not None:
            profile.organizations.add(school)
            pending.delete()
        elif self.cleaned_data.get('school_missing') and self.cleaned_data.get('institution'):
            fields = {'name': self.cleaned_data['institution'], 'city': self.cleaned_data.get('school_city') or '',
                      'kind': self.cleaned_data.get('school_kind') or 'school'}
            request = pending.first()
            if request is None:
                InstitutionRequest.objects.create(profile=profile, **fields)
            else:
                for key, value in fields.items():
                    setattr(request, key, value)
                request.save(update_fields=list(fields))
        else:
            pending.delete()
        name = self.cleaned_data.get('institution') or ''
        if profile.institution != name:
            profile.institution = name
            profile.save(update_fields=['institution'])

    def questionnaire_rows(self):
        """The questionnaire for the template: key -> (fields, 'visible to everybody' switch)."""
        return {key: ([self[name] for name in names], self['show_' + key]) for key, names in QUESTIONNAIRE_LAYOUT}

    def save(self, commit=True):
        self.instance.privacy = {key: bool(self.cleaned_data['show_' + key]) for key in profile_card.KEYS}
        profile = super().save(commit)
        if commit:
            self.save_school()
            self.user.first_name = self.cleaned_data['first_name']
            self.user.last_name = self.cleaned_data['last_name']
            self.user.save(update_fields=['first_name', 'last_name'])
        return profile


class EmailChangeForm(Form):
    password = CharField(widget=forms.PasswordInput())
    email = forms.EmailField()

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_email(self):
        if User.objects.filter(email=self.cleaned_data['email']).exists():
            raise ValidationError(_('This email address is already taken.'))
        validate_email_domain(self.cleaned_data['email'])
        return self.cleaned_data['email']

    def clean_password(self):
        if not self.user.check_password(self.cleaned_data['password']):
            raise ValidationError(_('Invalid password'))
        return self.cleaned_data['password']


class DownloadDataForm(Form):
    comment_download = BooleanField(required=False, label=_('Download comments?'))
    submission_download = BooleanField(required=False, label=_('Download submissions?'))
    submission_problem_glob = CharField(initial='*', label=_('Filter by problem code glob:'), max_length=100)
    submission_results = MultipleChoiceField(
        required=False,
        widget=Select2MultipleWidget(
            attrs={'style': 'width: 260px', 'data-placeholder': _('Leave empty to include all submissions')},
        ),
        choices=sorted(map(itemgetter(0, 0), Submission.RESULT)),
        label=_('Filter by result:'),
    )

    def clean(self):
        can_download = ('comment_download', 'submission_download')
        if not any(self.cleaned_data[v] for v in can_download):
            raise ValidationError(_('Please select at least one thing to download.'))
        return self.cleaned_data

    def clean_submission_problem_glob(self):
        if not self.cleaned_data['submission_download']:
            return '*'
        return self.cleaned_data['submission_problem_glob']

    def clean_submission_result(self):
        if not self.cleaned_data['submission_download']:
            return ()
        return self.cleaned_data['submission_result']


class ProblemSubmitForm(ModelForm):
    source = CharField(max_length=MAX_PROJECT, widget=AceWidget(theme='twilight', no_ace_media=True))
    judge = ChoiceField(choices=(), widget=forms.HiddenInput(), required=False)

    def __init__(self, *args, judge_choices=(), **kwargs):
        super(ProblemSubmitForm, self).__init__(*args, **kwargs)
        self.fields['language'].empty_label = None
        self.fields['language'].label_from_instance = attrgetter('display_name')
        self.fields['language'].queryset = Language.objects.filter(judges__online=True).distinct()
        # OshSU: скрываем выбор судьи от пользователя — bridge распределяет
        # автоматически. Поле judge остаётся HiddenInput с пустым choices.

    def clean(self):
        cleaned = super().clean()
        language = cleaned.get('language')
        source = cleaned.get('source') or ''
        if language is not None and language.key not in FILE_LANGUAGES and len(source) > MAX_SOURCE:
            self.add_error('source', _('The code must be at most 65536 characters long.'))
        return cleaned

    class Meta:
        model = Submission
        fields = ['language']


class EditOrganizationForm(ModelForm):
    class Meta:
        model = Organization
        fields = ['about', 'logo_override_image', 'admins']
        widgets = {'admins': Select2MultipleWidget(attrs={'style': 'width: 200px'})}
        widgets['about'] = MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('organization_preview')})


class CustomAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super(CustomAuthenticationForm, self).__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({'placeholder': _('Username')})
        self.fields['password'].widget.attrs.update({'placeholder': _('Password')})

        self.has_google_auth = site_secrets.google_ready()
        self.has_facebook_auth = self._has_social_auth('FACEBOOK')
        self.has_github_auth = self._has_social_auth('GITHUB_SECURE')

    def _has_social_auth(self, key):
        return (getattr(settings, 'SOCIAL_AUTH_%s_KEY' % key, None) and
                getattr(settings, 'SOCIAL_AUTH_%s_SECRET' % key, None))

    def clean(self):
        username = self.cleaned_data.get('username')
        address = real_ip(self.request.META) if self.request is not None else ''
        if username and login_guard.login_blocked(username, address):
            raise ValidationError(TOO_MANY_ATTEMPTS, code='too_many_attempts')
        try:
            cleaned = super().clean()
        except ValidationError:
            if username:
                login_guard.login_failed(username, address)
            raise
        if username:
            login_guard.login_passed(username, address)
        return cleaned


class NoAutoCompleteCharField(forms.CharField):
    def widget_attrs(self, widget):
        attrs = super(NoAutoCompleteCharField, self).widget_attrs(widget)
        attrs['autocomplete'] = 'off'
        return attrs


class TOTPForm(Form):
    TOLERANCE = settings.DMOJ_TOTP_TOLERANCE_HALF_MINUTES

    totp_or_scratch_code = NoAutoCompleteCharField(required=False, widget=forms.TextInput(attrs={'autofocus': True}))

    def __init__(self, *args, **kwargs):
        self.profile = kwargs.pop('profile')
        super().__init__(*args, **kwargs)

    def full_clean(self):
        if self.is_bound and login_guard.second_step_blocked(self.profile.id):
            self._errors = forms.utils.ErrorDict()
            self.cleaned_data = {}
            self.add_error(None, ValidationError(TOO_MANY_ATTEMPTS, code='too_many_attempts'))
            return
        super().full_clean()
        if self.is_bound:
            if self._errors:
                login_guard.second_step_failed(self.profile.id)
            else:
                login_guard.second_step_passed(self.profile.id)

    def clean(self):
        totp_or_scratch_code = self.cleaned_data.get('totp_or_scratch_code')
        try:
            validator = two_factor_validators_by_length[len(totp_or_scratch_code)]
        except KeyError:
            raise ValidationError(_('Invalid code length.'))
        validator['regex_validator'](totp_or_scratch_code)
        if validator['verify'](totp_or_scratch_code, self.profile):
            raise ValidationError(validator['err'])


class TOTPEnableForm(TOTPForm):
    def __init__(self, *args, **kwargs):
        self.totp_key = kwargs.pop('totp_key')
        super().__init__(*args, **kwargs)

    def clean(self):
        totp_validate = two_factor_validators_by_length[TOTP_CODE_LENGTH]
        code = self.cleaned_data.get('totp_or_scratch_code')
        totp_validate['regex_validator'](code)
        if not pyotp.TOTP(self.totp_key).verify(code, valid_window=settings.DMOJ_TOTP_TOLERANCE_HALF_MINUTES):
            raise ValidationError(totp_validate['err'])


class TwoFactorLoginForm(TOTPForm):
    webauthn_response = forms.CharField(widget=forms.HiddenInput(), required=False)

    def __init__(self, *args, **kwargs):
        self.webauthn_challenge = kwargs.pop('webauthn_challenge')
        self.webauthn_origin = kwargs.pop('webauthn_origin')
        super().__init__(*args, **kwargs)

    def clean(self):
        totp_or_scratch_code = self.cleaned_data.get('totp_or_scratch_code')
        if self.profile.is_webauthn_enabled and self.cleaned_data.get('webauthn_response'):
            if len(self.cleaned_data['webauthn_response']) > 65536:
                raise ValidationError(_('Invalid WebAuthn response.'))

            if not self.webauthn_challenge:
                raise ValidationError(_('No WebAuthn challenge issued.'))

            response = json.loads(self.cleaned_data['webauthn_response'])
            try:
                credential = self.profile.webauthn_credentials.get(cred_id=response.get('id', ''))
            except WebAuthnCredential.DoesNotExist:
                raise ValidationError(_('Invalid WebAuthn credential ID.'))

            user = credential.webauthn_user
            # Work around a useless check in the webauthn package.
            user.credential_id = credential.cred_id
            assertion = webauthn.WebAuthnAssertionResponse(
                webauthn_user=user,
                assertion_response=response.get('response'),
                challenge=self.webauthn_challenge,
                origin=self.webauthn_origin,
                uv_required=False,
            )

            try:
                sign_count = assertion.verify()
            except Exception as e:
                raise ValidationError(str(e))

            credential.counter = sign_count
            credential.save(update_fields=['counter'])
        elif totp_or_scratch_code:
            if self.profile.is_totp_enabled and self.profile.check_totp_code(totp_or_scratch_code):
                return
            elif self.profile.scratch_codes and totp_or_scratch_code in json.loads(self.profile.scratch_codes):
                scratch_codes = json.loads(self.profile.scratch_codes)
                scratch_codes.remove(totp_or_scratch_code)
                self.profile.scratch_codes = json.dumps(scratch_codes)
                self.profile.save(update_fields=['scratch_codes'])
                return
            elif self.profile.is_totp_enabled:
                raise ValidationError(_('Invalid two-factor authentication token or scratch code.'))
            else:
                raise ValidationError(_('Invalid scratch code.'))
        else:
            raise ValidationError(_('Must specify either totp_token or webauthn_response.'))


class ProblemCloneForm(Form):
    code = CharField(max_length=20, validators=[RegexValidator('^[a-z0-9]+$', _('Problem code must be ^[a-z0-9]+$'))])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if getattr(settings, 'DMOJ_NUMERIC_PROBLEM_CODES', False):
            self.fields['code'].required = False
            self.fields['code'].disabled = True
            self.fields['code'].widget = forms.HiddenInput()

    def clean_code(self):
        code = self.cleaned_data['code']
        if getattr(settings, 'DMOJ_NUMERIC_PROBLEM_CODES', False):
            return ''
        if Problem.objects.filter(code=code).exists():
            raise ValidationError(_('Problem with code already exists.'))
        return code


class ContestCloneForm(Form):
    key = CharField(max_length=20, validators=[RegexValidator('^[a-z0-9]+$', _('Contest id must be ^[a-z0-9]+$'))])

    def clean_key(self):
        key = self.cleaned_data['key']
        if Contest.objects.filter(key=key).exists():
            raise ValidationError(_('Contest with key already exists.'))
        return key


class ProblemPointsVoteForm(ModelForm):
    note = CharField(max_length=8192, required=False)

    class Meta:
        model = ProblemPointsVote
        fields = ['points', 'note']
