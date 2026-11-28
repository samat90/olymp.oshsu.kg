"""Add the ready-made public card decks from scripts/content/decks/<key>.json to the site.

Purely additive: a deck whose key already exists (even deleted) is skipped, nothing is changed or removed.
Runs after every deploy (scripts/deploy.sh).
"""
import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from judge.models import Deck, Profile
from judge.utils.cards import add_cards

DEFAULT_DIR = os.path.join(settings.BASE_DIR, 'scripts', 'content', 'decks')


class Command(BaseCommand):
    help = 'Add the ready-made card decks (only those not on the site yet).'

    def add_arguments(self, parser):
        parser.add_argument('--dir', default=DEFAULT_DIR)
        parser.add_argument('--author', default='samat1')

    def handle(self, *args, **options):
        root = options['dir']
        if not os.path.isdir(root):
            self.stdout.write('Decks: no folder %s' % root)
            return
        author = Profile.objects.filter(user__username=options['author']).first()
        if author is None:
            self.stdout.write('Decks: no user %s, skipped' % options['author'])
            return
        for name in sorted(os.listdir(root)):
            if not name.endswith('.json'):
                continue
            with open(os.path.join(root, name), encoding='utf-8') as f:
                spec = json.load(f)
            if Deck.objects.filter(key=spec['key']).exists():
                continue
            pairs = [tuple(pair) for pair in spec['cards']]
            if not pairs or any(len(p) != 2 or not all(p) for p in pairs):
                raise CommandError('%s: every card needs two sides' % name)
            with transaction.atomic():
                deck = Deck.objects.create(author=author, key=spec['key'], title=spec['title'],
                                           subject=spec.get('subject', ''), language=spec.get('language', 'ru'),
                                           description=spec.get('description', ''))
                add_cards(deck, pairs)
            self.stdout.write('Decks: added «%s» (/cards/%s/, %d cards)' % (deck.title, deck.key, len(pairs)))
