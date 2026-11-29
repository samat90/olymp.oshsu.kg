"""Flashcards for self-study: decks anyone can make, spaced repetition and self-tests."""
import secrets

from django.db import models
from django.db.models import CASCADE
from django.utils.translation import gettext_lazy as _

from judge.models.profile import Profile


def new_deck_key():
    alphabet = 'abcdefghjkmnpqrstuvwxyz23456789'
    while True:
        key = ''.join(secrets.choice(alphabet) for _unused in range(8))
        if not Deck.objects.filter(key=key).exists():
            return key


class Deck(models.Model):
    PUBLIC = 'public'
    LINK = 'link'
    ACCESS = ((PUBLIC, _('Открытый')), (LINK, _('По ссылке')))
    LANGUAGES = (('ru', 'Русский'), ('ky', 'Кыргызча'), ('en', 'English'))
    MAX_CARDS = 500

    author = models.ForeignKey(Profile, verbose_name=_('author'), related_name='decks', on_delete=CASCADE)
    title = models.CharField(verbose_name=_('title'), max_length=120)
    description = models.TextField(verbose_name=_('description'), blank=True, max_length=2000)
    subject = models.CharField(verbose_name=_('subject'), max_length=60, blank=True, db_index=True)
    language = models.CharField(verbose_name=_('language'), max_length=2, choices=LANGUAGES, default='ru')
    access = models.CharField(verbose_name=_('access'), max_length=6, choices=ACCESS, default=PUBLIC)
    key = models.CharField(verbose_name=_('link key'), max_length=24, unique=True)
    is_hidden = models.BooleanField(verbose_name=_('hidden by admin'), default=False)
    is_deleted = models.BooleanField(verbose_name=_('deleted by the author'), default=False)
    cards_count = models.PositiveIntegerField(verbose_name=_('cards'), default=0)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True)
    updated = models.DateTimeField(verbose_name=_('updated'), auto_now=True, db_index=True)

    class Meta:
        verbose_name = _('card deck')
        verbose_name_plural = _('card decks')
        ordering = ['-updated']

    def __str__(self):
        return self.title

    @staticmethod
    def is_admin(user):
        return user.is_authenticated and (user.is_superuser or (user.is_staff and user.has_perm('judge.change_deck')))

    def can_edit(self, user):
        if not user.is_authenticated or self.is_deleted:
            return False
        return self.author_id == user.profile.id or self.is_admin(user)

    def can_view(self, user):
        if self.is_deleted:
            return False
        return not self.is_hidden or self.can_edit(user)

    def recount(self):
        self.cards_count = self.cards.count()
        self.save(update_fields=['cards_count', 'updated'])


class Card(models.Model):
    deck = models.ForeignKey(Deck, verbose_name=_('card deck'), related_name='cards', on_delete=CASCADE)
    order = models.PositiveIntegerField(verbose_name=_('order'), default=0)
    front = models.TextField(verbose_name=_('front side'), max_length=1000)
    back = models.TextField(verbose_name=_('back side'), max_length=1000)

    class Meta:
        verbose_name = _('card')
        verbose_name_plural = _('cards')
        ordering = ['deck', 'order', 'id']

    def __str__(self):
        return self.front[:60]


class CardState(models.Model):
    """Where a card stands for one user in the Leitner boxes."""

    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='card_states', on_delete=CASCADE)
    card = models.ForeignKey(Card, verbose_name=_('card'), related_name='states', on_delete=CASCADE)
    box = models.PositiveSmallIntegerField(verbose_name=_('box'), default=0)
    due = models.DateTimeField(verbose_name=_('next review'), db_index=True)
    reviews = models.PositiveIntegerField(verbose_name=_('reviews'), default=0)
    correct = models.PositiveIntegerField(verbose_name=_('correct answers'), default=0)

    class Meta:
        verbose_name = _('card progress')
        verbose_name_plural = _('card progress')
        constraints = [models.UniqueConstraint(fields=['profile', 'card'], name='card_state_unique')]


class DeckResult(models.Model):
    """One finished self-test on a deck."""

    profile = models.ForeignKey(Profile, verbose_name=_('user'), related_name='deck_results', on_delete=CASCADE)
    deck = models.ForeignKey(Deck, verbose_name=_('card deck'), related_name='results', on_delete=CASCADE)
    score = models.PositiveSmallIntegerField(verbose_name=_('score'))
    total = models.PositiveSmallIntegerField(verbose_name=_('total'))
    details = models.JSONField(verbose_name=_('answers'), default=list, blank=True)
    # One test page is graded once, even when it is sent twice at the same moment.
    nonce = models.CharField(verbose_name=_('test number'), max_length=24, null=True, blank=True, unique=True)
    created = models.DateTimeField(verbose_name=_('created'), auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = _('deck test result')
        verbose_name_plural = _('deck test results')
        ordering = ['-created', '-id']

    @property
    def percent(self):
        return round(100 * self.score / self.total) if self.total else 0
