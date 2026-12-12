"""Questions of participants to the jury during a contest, the jury's answers and announcements.

/contest/<key>/questions/ shows, for a participant, their own questions and everything the jury made public;
for the jury, every question with the unanswered ones first and a form to answer each.
"""
from django.contrib import messages
from django.http import Http404, HttpResponseForbidden, HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.generic import DetailView

from judge.models import ContestParticipation, ContestQuestion
from judge.utils.views import TitleMixin
from judge.views.contests import ContestMixin

MAX_OPEN_QUESTIONS = 5
SEEN_KEY = 'cq_seen_%d'


class ContestQuestions(TitleMixin, ContestMixin, DetailView):
    template_name = 'contest/questions.html'

    def get_title(self):
        return _('Вопросы жюри: %s') % self.object.name

    @property
    def is_jury(self):
        return self.can_edit or self.is_editor

    def live_participation(self):
        """The person's live participation in this contest, if it is still running, else None."""
        profile = self.request.profile
        if profile is None or profile.current_contest_id is None:
            return None
        participation = profile.current_contest
        if (participation.contest_id != self.object.id or participation.virtual != ContestParticipation.LIVE or
                participation.ended):
            return None
        return participation

    def can_ask(self):
        return (self.live_participation() is not None and not self.request.profile.mute and
                self.object.started and not self.object.ended)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if not (self.object.started or self.is_jury):
            raise Http404()
        questions = ContestQuestion.visible_to(self.object, self.request.profile, self.is_jury) \
            .select_related('author__user', 'answered_by__user', 'problem__problem')
        if self.is_jury:
            questions = sorted(questions, key=lambda q: (q.is_answered, -q.time.timestamp()))
        problems = self.object.contest_problems.select_related('problem').order_by('order')
        selected = self.request.GET.get('problem', '')
        context.update({
            'questions': questions,
            'is_jury': self.is_jury,
            'can_ask': self.can_ask(),
            'contest_problems': problems,
            'selected_problem': selected,
            'max_open': MAX_OPEN_QUESTIONS,
        })
        if self.request.user.is_authenticated:
            self.request.session[SEEN_KEY % self.object.id] = timezone.now().isoformat()
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not request.user.is_authenticated:
            return HttpResponseForbidden()
        action = request.POST.get('action')
        if action == 'ask':
            self.ask()
        elif action in ('answer', 'announce'):
            if not self.is_jury:
                return HttpResponseForbidden()
            self.answer() if action == 'answer' else self.announce()
        else:
            return HttpResponseForbidden()
        return HttpResponseRedirect(reverse('contest_questions', args=[self.object.key]))

    def ask(self):
        if not self.can_ask():
            messages.error(self.request, _('Задавать вопросы можно только во время олимпиады её участникам.'))
            return
        text = self.request.POST.get('text', '').strip()[:2000]
        if not text:
            messages.error(self.request, _('Напишите вопрос.'))
            return
        profile = self.request.profile
        open_count = ContestQuestion.objects.filter(contest=self.object, author=profile, is_announcement=False,
                                                    answer='').count()
        if open_count >= MAX_OPEN_QUESTIONS:
            messages.error(self.request, _('У вас уже %d вопросов без ответа. Дождитесь ответа жюри.') % open_count)
            return
        problem = self.object.contest_problems.filter(problem__code=self.request.POST.get('problem', '')).first()
        ContestQuestion.objects.create(contest=self.object, author=profile, problem=problem, text=text)
        messages.success(self.request, _('Вопрос отправлен жюри. Ответ появится на этой странице.'))

    def answer(self):
        try:
            question = ContestQuestion.objects.get(contest=self.object, is_announcement=False,
                                                   id=int(self.request.POST.get('question', 0)))
        except (ValueError, ContestQuestion.DoesNotExist):
            raise Http404()
        text = self.request.POST.get('answer', '').strip()[:4000]
        if not text:
            messages.error(self.request, _('Напишите ответ.'))
            return
        question.answer = text
        question.answered_by = self.request.profile
        question.answer_time = timezone.now()
        question.is_public = self.request.POST.get('public') == '1'
        question.save()
        messages.success(self.request, _('Ответ сохранён.'))

    def announce(self):
        text = self.request.POST.get('text', '').strip()[:2000]
        if not text:
            messages.error(self.request, _('Напишите объявление.'))
            return
        problem = self.object.contest_problems.filter(problem__code=self.request.POST.get('problem', '')).first()
        ContestQuestion.objects.create(contest=self.object, author=self.request.profile, problem=problem, text=text,
                                       is_announcement=True, is_public=True)
        messages.success(self.request, _('Объявление опубликовано для всех участников.'))
