import base64
import binascii
import datetime
import hashlib
import itertools
import json
import os
from operator import attrgetter, itemgetter
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import Permission, User
from django.contrib.auth.views import LoginView, PasswordChangeView, PasswordResetView, redirect_to_login
from django.contrib.contenttypes.models import ContentType
from django.contrib.sites.shortcuts import get_current_site
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Min
from django.db.models.functions import ExtractYear, TruncDate
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.functional import cached_property
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, FormView, ListView, TemplateView, View
from reversion import revisions

from judge.forms import CustomAuthenticationForm, DownloadDataForm, EmailChangeForm, ProfileForm, newsletter_id
from judge.models import Profile, Quiz, Submission, taxon_label
from judge.ratings import rating_class, rating_progress
from judge.tasks import prepare_user_data
from judge.utils import feedback
from judge.utils.avatar import AvatarError, remove_avatar, set_avatar
from judge.utils.celery import task_status_by_id, task_status_url_by_id
from judge.utils.infinite_paginator import InfinitePaginationMixin
from judge.utils.mail import send_mail
from judge.utils.problems import contest_completed_ids, user_completed_ids
from judge.utils import profile_card, site_secrets, study_profile, teacher_request
from judge.utils.ranker import ranker
from judge.utils.strings import script_json
from judge.utils.subscription import Subscription
from judge.utils.views import DiggPaginatorMixin, QueryStringSortMixin, TitleMixin, add_file_response, generic_message
from . import quiz as quiz_views
from .contests import ContestRanking

__all__ = ['UserPage', 'UserAboutPage', 'UserProblemsPage', 'UserDownloadData', 'UserPrepareData',
           'users', 'edit_profile']


def remap_keys(iterable, mapping):
    return [dict((mapping.get(k, k), v) for k, v in item.items()) for item in iterable]


class UserMixin(object):
    model = Profile
    slug_field = 'user__username'
    slug_url_kwarg = 'user'
    context_object_name = 'user'

    def render_to_response(self, context, **response_kwargs):
        return super(UserMixin, self).render_to_response(context, **response_kwargs)


class UserPage(TitleMixin, UserMixin, DetailView):
    template_name = 'user/user-base.html'

    def get_object(self, queryset=None):
        if self.kwargs.get(self.slug_url_kwarg, None) is None:
            return self.request.profile
        return super(UserPage, self).get_object(queryset)

    def dispatch(self, request, *args, **kwargs):
        if self.kwargs.get(self.slug_url_kwarg, None) is None:
            if not self.request.user.is_authenticated:
                return redirect_to_login(self.request.get_full_path())
        try:
            return super(UserPage, self).dispatch(request, *args, **kwargs)
        except Http404:
            return generic_message(request, _('No such user'), _('No user handle "%s".') %
                                   self.kwargs.get(self.slug_url_kwarg, None), status=404)

    def get_title(self):
        return (_('My account') if self.request.user == self.object.user else
                _('User %s') % self.object.display_name)

    # TODO: the same code exists in problem.py, maybe move to problems.py?
    @cached_property
    def profile(self):
        if not self.request.user.is_authenticated:
            return None
        return self.request.profile

    @cached_property
    def in_contest(self):
        return self.profile is not None and self.profile.current_contest is not None

    def get_completed_problems(self):
        if self.in_contest:
            return contest_completed_ids(self.profile.current_contest)
        else:
            return user_completed_ids(self.profile) if self.profile is not None else ()

    def get_context_data(self, **kwargs):
        context = super(UserPage, self).get_context_data(**kwargs)

        context['hide_solved'] = int(self.hide_solved)
        context['authored'] = self.object.authored_problems.filter(is_public=True, is_organization_private=False) \
                                  .select_related('group').order_by('code')
        rating = self.object.ratings.order_by('-contest__end_time')[:1]
        context['rating'] = rating[0] if rating else None

        context['rank'] = Profile.objects.filter(
            is_unlisted=False, performance_points__gt=self.object.performance_points,
        ).exclude(id=self.object.id).count() + 1

        if rating:
            context['rating_rank'] = Profile.objects.filter(
                is_unlisted=False, rating__gt=self.object.rating,
            ).count() + 1
        context.update(self.object.ratings.aggregate(min_rating=Min('rating'), max_rating=Max('rating'),
                                                     contests=Count('contest')))
        # Other people see the quiz tab only when the author has open quizzes.
        if self.request.user != self.object.user:
            context['public_quiz_count'] = Quiz.objects.filter(author=self.object, is_deleted=False, is_hidden=False,
                                                               access=Quiz.PUBLIC, questions__isnull=False,
                                                               purpose=Quiz.QUIZ) \
                .distinct().count()
        return context

    def get(self, request, *args, **kwargs):
        self.hide_solved = request.GET.get('hide_solved') == '1' if 'hide_solved' in request.GET else False
        return super(UserPage, self).get(request, *args, **kwargs)


class CustomLoginView(LoginView):
    template_name = 'registration/login.html'
    extra_context = {'title': gettext_lazy('Login')}
    authentication_form = CustomAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        self.request.session['password_pwned'] = False
        return super().form_valid(form)


class CustomPasswordChangeView(PasswordChangeView):
    template_name = 'registration/password_change_form.html'

    def form_valid(self, form):
        self.request.session['password_pwned'] = False
        return super().form_valid(form)


EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


class UserAboutPage(UserPage):
    template_name = 'user/user-about.html'

    def get_context_data(self, **kwargs):
        context = super(UserAboutPage, self).get_context_data(**kwargs)
        ratings = context['ratings'] = self.object.ratings.order_by('-contest__end_time').select_related('contest') \
            .defer('contest__description')

        context['rating_data'] = script_json([{
            'label': rating.contest.name,
            'rating': rating.rating,
            'ranking': rating.rank,
            'link': '%s#!%s' % (reverse('contest_ranking', args=(rating.contest.key,)), self.object.user.username),
            'timestamp': (rating.contest.end_time - EPOCH).total_seconds() * 1000,
            'date': date_format(timezone.localtime(rating.contest.end_time), _('M j, Y, G:i')),
            'class': rating_class(rating.rating),
            'height': '%.3fem' % rating_progress(rating.rating),
        } for rating in ratings])

        submissions = (
            self.object.submission_set
            .annotate(date_only=TruncDate('date'))
            .values('date_only').annotate(cnt=Count('id'))
        )

        context['submission_data'] = script_json({
            date_counts['date_only'].isoformat(): date_counts['cnt'] for date_counts in submissions
        })
        context['study'] = study_profile.build(self.request, self.object)
        context['card'] = profile_card.build(self.object, self.request.user)
        if self.object.user_id == self.request.user.id:
            context['teacher_request'] = teacher_request.request_to_show(self.object)
            context['can_ask_teacher'] = teacher_request.can_ask(self.object)
            teacher_request.clear_news(self.object)
        context['submission_metadata'] = script_json({
            'min_year': (
                self.object.submission_set
                .annotate(year_only=ExtractYear('date'))
                .aggregate(min_year=Min('year_only'))['min_year']
            ),
        })
        return context


class UserProblemsPage(UserPage):
    template_name = 'user/user-problems.html'

    def get_context_data(self, **kwargs):
        context = super(UserProblemsPage, self).get_context_data(**kwargs)

        result = Submission.objects.filter(user=self.object, is_archived=False, points__gt=0, problem__is_public=True,
                                           problem__is_organization_private=False) \
            .exclude(problem__in=self.get_completed_problems() if self.hide_solved else []) \
            .values('problem__id', 'problem__code', 'problem__name', 'problem__points', 'problem__group__full_name',
                    'problem__group__name', 'problem__group__full_name_ky', 'problem__group__full_name_en') \
            .distinct().annotate(points=Max('points')).order_by('problem__group__full_name', 'problem__code')

        def process_group(group, problems_iter):
            problems = list(problems_iter)
            points = sum(map(itemgetter('points'), problems))
            return {'name': taxon_label(*group), 'problems': problems, 'points': points}

        context['best_submissions'] = [
            process_group(group, problems) for group, problems in itertools.groupby(
                remap_keys(result, {
                    'problem__code': 'code', 'problem__name': 'name', 'problem__points': 'total',
                }), itemgetter('problem__group__full_name', 'problem__group__name', 'problem__group__full_name_ky',
                               'problem__group__full_name_en'))
        ]
        return context


class UserQuizzesPage(UserPage):
    """«Мои викторины» in the owner's profile (also /quiz/my/); other people see the author's open quizzes."""
    template_name = 'user/user-quizzes.html'

    def get_title(self):
        if self.request.user == self.object.user:
            return _('Мои викторины')
        return _('Викторины: %s') % self.object.display_name

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(quiz_views.profile_quizzes(self.request, self.object, self.request.user == self.object.user))
        return context


class UserDataMixin:
    @cached_property
    def data_path(self):
        return os.path.join(settings.DMOJ_USER_DATA_CACHE, '%s.zip' % self.request.profile.id)

    def dispatch(self, request, *args, **kwargs):
        if not settings.DMOJ_USER_DATA_DOWNLOAD or self.request.profile.mute:
            raise Http404()
        return super().dispatch(request, *args, **kwargs)


class UserPrepareData(LoginRequiredMixin, UserDataMixin, TitleMixin, FormView):
    template_name = 'user/prepare-data.html'
    form_class = DownloadDataForm

    @cached_property
    def _now(self):
        return timezone.now()

    @cached_property
    def can_prepare_data(self):
        return (
            self.request.profile.data_last_downloaded is None or
            self.request.profile.data_last_downloaded + settings.DMOJ_USER_DATA_DOWNLOAD_RATELIMIT < self._now or
            not os.path.exists(self.data_path)
        )

    @cached_property
    def data_cache_key(self):
        return 'celery_status_id:user_data_download_%s' % self.request.profile.id

    @cached_property
    def in_progress_url(self):
        status_id = cache.get(self.data_cache_key)
        status = task_status_by_id(status_id).status if status_id else None
        return (
            self.build_task_url(status_id)
            if status in ('PENDING', 'PROGRESS', 'STARTED')
            else None
        )

    def build_task_url(self, status_id):
        return task_status_url_by_id(
            status_id, message=_('Preparing your data...'), redirect=reverse('user_prepare_data'),
        )

    def get_title(self):
        return _('Download your data')

    def form_valid(self, form):
        self.request.profile.data_last_downloaded = self._now
        self.request.profile.save()
        status = prepare_user_data.delay(self.request.profile.id, json.dumps(form.cleaned_data))
        cache.set(self.data_cache_key, status.id)
        return HttpResponseRedirect(self.build_task_url(status.id))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['can_prepare_data'] = self.can_prepare_data
        context['can_download_data'] = os.path.exists(self.data_path)
        context['in_progress_url'] = self.in_progress_url
        context['ratelimit'] = settings.DMOJ_USER_DATA_DOWNLOAD_RATELIMIT

        if not self.can_prepare_data:
            context['time_until_can_prepare'] = (
                settings.DMOJ_USER_DATA_DOWNLOAD_RATELIMIT - (self._now - self.request.profile.data_last_downloaded)
            )
        return context

    def post(self, request, *args, **kwargs):
        if not self.can_prepare_data or self.in_progress_url is not None:
            raise PermissionDenied()
        return super().post(request, *args, **kwargs)


class UserDownloadData(LoginRequiredMixin, UserDataMixin, View):
    def get(self, request, *args, **kwargs):
        if not os.path.exists(self.data_path):
            raise Http404()

        response = HttpResponse()

        if hasattr(settings, 'DMOJ_USER_DATA_INTERNAL'):
            url_path = '%s/%s.zip' % (settings.DMOJ_USER_DATA_INTERNAL, self.request.profile.id)
        else:
            url_path = None
        add_file_response(request, response, url_path, self.data_path)

        response['Content-Type'] = 'application/zip'
        response['Content-Disposition'] = 'attachment; filename=%s-data.zip' % self.request.user.username
        return response


@login_required
def edit_profile(request):
    if request.profile.mute:
        return generic_message(request, _("Can't edit profile"), _('Your account is muted.'), status=403)
    if request.method == 'POST':
        form = ProfileForm(request.POST, instance=request.profile, user=request.user)
        if form.is_valid():
            with revisions.create_revision(atomic=True):
                form.save()
                revisions.set_user(request.user)
                revisions.set_comment(_('Updated on site'))

            if newsletter_id is not None:
                try:
                    subscription = Subscription.objects.get(user=request.user, newsletter_id=newsletter_id)
                except Subscription.DoesNotExist:
                    if form.cleaned_data['newsletter']:
                        Subscription(user=request.user, newsletter_id=newsletter_id, subscribed=True).save()
                else:
                    if subscription.subscribed != form.cleaned_data['newsletter']:
                        subscription.update(('unsubscribe', 'subscribe')[form.cleaned_data['newsletter']])

            perm = Permission.objects.get(codename='test_site', content_type=ContentType.objects.get_for_model(Profile))
            if form.cleaned_data['test_site']:
                request.user.user_permissions.add(perm)
            else:
                request.user.user_permissions.remove(perm)

            feedback.saved(request)
            return HttpResponseRedirect(request.path)
    else:
        form = ProfileForm(instance=request.profile, user=request.user)
        if newsletter_id is not None:
            try:
                subscription = Subscription.objects.get(user=request.user, newsletter_id=newsletter_id)
            except Subscription.DoesNotExist:
                form.fields['newsletter'].initial = False
            else:
                form.fields['newsletter'].initial = subscription.subscribed
        form.fields['test_site'].initial = request.user.has_perm('judge.test_site')

    return render(request, 'user/edit-profile.html', {
        'require_staff_2fa': settings.DMOJ_REQUIRE_STAFF_2FA,
        'form': form, 'title': _('Edit profile'), 'profile': request.profile,
        'can_download_data': bool(settings.DMOJ_USER_DATA_DOWNLOAD),
        'has_google_auth': site_secrets.google_ready(),
        'google_connected': request.user.social_auth.filter(provider='google-oauth2').exists(),
        'has_math_config': bool(settings.MATHOID_URL),
        'ignore_user_script': True,
        'TIMEZONE_MAP': settings.TIMEZONE_MAP,
    })


@require_POST
@login_required
def upload_avatar(request):
    if request.profile.mute:
        return generic_message(request, _("Can't edit profile"), _('Your account is muted.'), status=403)
    upload = request.FILES.get('avatar')
    if upload is None:
        return HttpResponseRedirect(reverse('user_edit_profile'))
    try:
        set_avatar(request.profile, upload)
    except AvatarError as e:
        return generic_message(request, _('Avatar'), str(e), status=400)
    feedback.saved(request, _('Photo updated'))
    return HttpResponseRedirect(reverse('user_edit_profile'))


@require_POST
@login_required
def delete_avatar(request):
    if request.profile.mute:
        return generic_message(request, _("Can't edit profile"), _('Your account is muted.'), status=403)
    remove_avatar(request.profile)
    feedback.deleted(request, _('Photo deleted'))
    return HttpResponseRedirect(reverse('user_edit_profile'))


@require_POST
@login_required
def generate_api_token(request):
    profile = request.profile
    with revisions.create_revision(atomic=True):
        revisions.set_user(request.user)
        revisions.set_comment(_('Generated API token for user'))
        return JsonResponse({'data': {'token': profile.generate_api_token()}})


@require_POST
@login_required
def remove_api_token(request):
    profile = request.profile
    with revisions.create_revision(atomic=True):
        profile.api_token = None
        profile.save()
        revisions.set_user(request.user)
        revisions.set_comment(_('Removed API token for user'))
    return JsonResponse({})


@require_POST
@login_required
def generate_scratch_codes(request):
    profile = request.profile
    with revisions.create_revision(atomic=True):
        revisions.set_user(request.user)
        revisions.set_comment(_('Generated scratch codes for user'))
    return JsonResponse({'data': {'codes': profile.generate_scratch_codes()}})


class UserList(QueryStringSortMixin, InfinitePaginationMixin, DiggPaginatorMixin, TitleMixin, ListView):
    model = Profile
    title = gettext_lazy('Leaderboard')
    context_object_name = 'users'
    template_name = 'user/list.html'
    paginate_by = 100
    all_sorts = frozenset(('points', 'problem_count', 'rating', 'performance_points'))
    default_desc = all_sorts
    default_sort = '-performance_points'

    def get_queryset(self):
        return (Profile.objects.filter(is_unlisted=False).order_by(self.order, 'id').select_related('user')
                .only('display_rank', 'is_teacher', 'is_developer', 'user__username', 'username_display_override',
                      'points', 'rating', 'performance_points', 'problem_count'))

    def get_context_data(self, **kwargs):
        context = super(UserList, self).get_context_data(**kwargs)
        context['users'] = ranker(
            context['users'],
            key=attrgetter('performance_points', 'problem_count'),
            rank=self.paginate_by * (context['page_obj'].number - 1),
        )
        context['first_page_href'] = '.'
        context.update(self.get_sort_context())
        context.update(self.get_sort_paginate_context())
        return context


user_list_view = UserList.as_view()


class FixedContestRanking(ContestRanking):
    contest = None

    def get_object(self, queryset=None):
        return self.contest


def users(request):
    if request.user.is_authenticated:
        participation = request.profile.current_contest
        if participation is not None:
            contest = participation.contest
            return FixedContestRanking.as_view(contest=contest)(request, contest=contest.key)
    return user_list_view(request)


def user_ranking_redirect(request):
    try:
        username = request.GET['handle']
    except KeyError:
        raise Http404()
    user = get_object_or_404(Profile, user__username=username)
    rank = Profile.objects.filter(is_unlisted=False, performance_points__gt=user.performance_points).count()
    rank += Profile.objects.filter(
        is_unlisted=False, performance_points__exact=user.performance_points, id__lt=user.id,
    ).count()
    page = rank // UserList.paginate_by
    return HttpResponseRedirect('%s%s#!%s' % (reverse('user_list'), '?page=%d' % (page + 1) if page else '', username))


class UserLogoutView(TitleMixin, TemplateView):
    template_name = 'registration/logout.html'
    title = gettext_lazy('You have been successfully logged out.')

    def post(self, request, *args, **kwargs):
        auth_logout(request)
        response = HttpResponseRedirect(request.get_full_path())
        # The next person at this computer must not get the old account's pages from the browser cache.
        response['Clear-Site-Data'] = '"cache"'
        return response


MINUTES_TO_SECONDS = 60


class CustomPasswordResetView(PasswordResetView):
    template_name = 'registration/password_reset.html'
    html_email_template_name = 'registration/password_reset_email.html'
    email_template_name = 'registration/password_reset_email.txt'

    def get_context_data(self, **kwargs):
        kwargs.setdefault('title', _('Восстановление пароля'))
        return super().get_context_data(mail_ready=site_secrets.mail_ready(),
                                        site_admin_email=settings.SITE_ADMIN_EMAIL, **kwargs)

    @property
    def extra_email_context(self):
        context = {'site_admin_email': settings.SITE_ADMIN_EMAIL, 'site_name': settings.SITE_NAME}
        if settings.OLYMP_PUBLIC_URL:
            # Never the Host header of the request: the link in the letter opens the account.
            public = urlsplit(settings.OLYMP_PUBLIC_URL)
            context.update(protocol=public.scheme, domain=public.netloc)
        return context

    def form_valid(self, form):
        address = form.cleaned_data['email'].strip().lower()
        key = 'pwreset-mail!%s' % hashlib.sha256(address.encode()).hexdigest()
        cache.add(key, 0, timeout=settings.DMOJ_PASSWORD_RESET_LIMIT_WINDOW * MINUTES_TO_SECONDS)
        if cache.incr(key) > settings.OLYMP_PASSWORD_RESET_PER_EMAIL:
            # The same answer as for a sent letter: it must not show whether the address is registered.
            return HttpResponseRedirect(self.get_success_url())
        return super().form_valid(form)

    def post(self, request, *args, **kwargs):
        if not site_secrets.mail_ready():
            return self.render_to_response(self.get_context_data(form=self.get_form_class()()))
        key = f'pwreset!{request.META["REMOTE_ADDR"]}'
        cache.add(key, 0, timeout=settings.DMOJ_PASSWORD_RESET_LIMIT_WINDOW * MINUTES_TO_SECONDS)
        if cache.incr(key) > settings.DMOJ_PASSWORD_RESET_LIMIT_COUNT:
            return HttpResponse(_('You have sent too many password reset requests. Please try again later.'),
                                content_type='text/plain', status=429)
        return super().post(request, *args, **kwargs)


class EmailChangeRequestView(LoginRequiredMixin, TitleMixin, FormView):
    title = gettext_lazy('Change your email')
    template_name = 'registration/email_change.html'
    form_class = EmailChangeForm

    activate_html_email_template_name = 'registration/email_change_activate_email.html'
    activate_email_template_name = 'registration/email_change_activate_email.txt'
    activate_subject_template_name = 'registration/email_change_activate_subject.txt'
    notify_html_email_template_name = 'registration/email_change_notify_email.html'
    notify_email_template_name = 'registration/email_change_notify_email.txt'
    notify_subject_template_name = 'registration/email_change_notify_subject.txt'

    def form_valid(self, form):
        signer = signing.TimestampSigner()
        new_email = form.cleaned_data['email']
        activation_key = base64.urlsafe_b64encode(signer.sign_object({
            'id': self.request.user.id,
            'email': new_email,
        }).encode()).decode()

        current_site = get_current_site(self.request)
        context = {
            'domain': current_site.domain,
            'site_name': current_site.name,
            'protocol': 'https' if self.request.is_secure() else 'http',
            'site_admin_email': settings.SITE_ADMIN_EMAIL,
            'expiry_minutes': settings.DMOJ_EMAIL_CHANGE_EXPIRY_MINUTES,
            'user': self.request.user,
            'activation_key': activation_key,
            'new_email': new_email,
        }
        send_mail(
            context,
            to_email=self.request.user.email,
            subject_template_name=self.notify_subject_template_name,
            email_template_name=self.notify_email_template_name,
            html_email_template_name=self.notify_html_email_template_name,
        )
        send_mail(
            context,
            to_email=new_email,
            subject_template_name=self.activate_subject_template_name,
            email_template_name=self.activate_email_template_name,
            html_email_template_name=self.activate_html_email_template_name,
        )

        return generic_message(
            self.request,
            _('Email change requested'),
            _('Please click on the link sent to %s.') % new_email,
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def post(self, request, *args, **kwargs):
        key = f'emailchange!{request.META["REMOTE_ADDR"]}'
        cache.add(key, 0, timeout=settings.DMOJ_EMAIL_CHANGE_LIMIT_WINDOW * MINUTES_TO_SECONDS)
        if cache.incr(key) > settings.DMOJ_EMAIL_CHANGE_LIMIT_COUNT:
            return HttpResponse(_('You have sent too many email change requests. Please try again later.'),
                                content_type='text/plain', status=429)
        return super().post(request, *args, **kwargs)


class EmailChangeActivateView(LoginRequiredMixin, View):
    class EmailChangeFailedError(Exception):
        pass

    def update_user_email(self, request, activation_key):
        signer = signing.TimestampSigner()
        try:
            data = signer.unsign_object(
                base64.urlsafe_b64decode(activation_key.encode()).decode(),
                max_age=settings.DMOJ_EMAIL_CHANGE_EXPIRY_MINUTES * MINUTES_TO_SECONDS,
            )
        except (binascii.Error, signing.BadSignature):
            raise self.EmailChangeFailedError(_('Invalid activation key. Please try again.'))
        except signing.SignatureExpired:
            raise self.EmailChangeFailedError(_('This request has expired. Please try again.'))
        if data['id'] != request.user.id:
            raise self.EmailChangeFailedError(
                _('Please try again while logged in to the account this email change was originally requested from.'),
            )
        from_email = request.user.email
        to_email = data['email']
        with revisions.create_revision(atomic=True):
            if User.objects.filter(email=to_email).exists():
                raise self.EmailChangeFailedError(
                    _('The email you originally requested has since been registered by another user. '
                      'Please try again with a new email.'),
                )
            request.user.email = to_email
            request.user.save()
            revisions.set_user(request.user)
            revisions.set_comment(_('Changed email address from %s to %s') % (from_email, to_email))
        return to_email

    def get(self, request, *args, **kwargs):
        try:
            to_email = self.update_user_email(request, kwargs['activation_key'])
        except self.EmailChangeFailedError as e:
            return generic_message(request, _('Email change failed'), str(e), status=403)
        else:
            return generic_message(
                request,
                _('Email successfully changed'),
                _('The email attached to your account has been changed to %s.') % to_email,
            )
