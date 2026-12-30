"""Schools, colleges and universities: forgiving search, picking one in the profile, requests for missing ones."""
from importlib import import_module

from django.apps import apps
from django.conf import settings
from django.contrib.admin.sites import site
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.forms import ProfileForm
from judge.models import InstitutionRequest, Organization
from judge.models.tests.util import create_user
from judge.utils.institution_search import Entry, institution_slug, query_variants, search, search_institutions, \
    words


class WordsTests(SimpleTestCase):
    def test_filler_and_number_sign_are_dropped(self):
        self.assertEqual(words('Средняя школа №5 им. А. Навои'), ['5', 'а', 'навои'])
        self.assertEqual(words('СШ № 5'), ['5'])
        self.assertEqual(words('Школа-гимназия №5а'), ['5', 'а'])

    def test_kyrgyz_letters_and_yo_fold(self):
        self.assertEqual(words('Өзгөн Ёлка'), ['озгон', 'елка'])

    def test_other_keyboard_layout_and_latin_are_tried(self):
        variants = query_variants('jiue')
        self.assertIn('ошгу', variants)
        self.assertIn('ош', ' '.join(query_variants('osh')))

    def test_slug_is_latin(self):
        self.assertEqual(institution_slug('Ошский государственный университет'), 'oshskiy-gosudarstvennyy-universitet')


class SearchOnSmallListTests(SimpleTestCase):
    def setUp(self):
        self.entries = [
            Entry(1, 'Ошский государственный университет', ['ОшГУ', 'OshSU'], 'Ош', 'university'),
            Entry(2, 'Кыргызско-Российский Славянский университет', ['КРСУ', 'KRSU'], 'Бишкек', 'university'),
            Entry(3, 'Школа-гимназия №5 им. Ж. Бокомбаева', [], 'Ош', 'school'),
            Entry(4, 'Школа-гимназия №50 им. Нышанова', [], 'Ош', 'school'),
            Entry(5, 'Ошский медицинский колледж', [], 'Ош', 'college'),
        ]

    def first(self, query):
        found = search(self.entries, query)
        return found[0].key if found else None

    def test_short_names_any_spelling(self):
        for query in ('ОшГУ', 'ошгу', 'ош гу', 'OshSU', 'oshsu', 'ОШГУ '):
            self.assertEqual(self.first(query), 1, query)
        for query in ('КРСУ', 'krsu', 'крсу славянский'):
            self.assertEqual(self.first(query), 2, query)

    def test_typed_on_the_wrong_keyboard_layout(self):
        self.assertEqual(self.first('jiue'), 1)
        self.assertEqual(self.first('rhce'), 2)

    def test_typos_and_word_order(self):
        self.assertEqual(self.first('ошскй государственый унверситет'), 1)
        self.assertEqual(self.first('университет ошский'), 1)
        self.assertEqual(self.first('славянский'), 2)
        self.assertEqual(self.first('бакомбаева'), 3)

    def test_school_numbers_in_any_form(self):
        for query in ('школа 5', '№5', '№ 5', 'сш №5', 'гимназия 5 ош', 'school 5', 'shkola 5', 'school no 5'):
            self.assertEqual(self.first(query), 3, query)
        self.assertEqual(self.first('школа 50'), 4)
        self.assertNotIn(4, [entry.key for entry in search(self.entries, 'школа 5')])

    def test_latin_spelling(self):
        self.assertEqual(self.first('Osh State University'), 1)
        self.assertEqual(self.first('osh medical college'), 5)

    def test_nothing_for_nonsense_or_empty(self):
        self.assertEqual(search(self.entries, 'zzqqxx'), [])
        self.assertEqual(search(self.entries, ''), [])
        self.assertEqual(search(self.entries, '  №  '), [])


class SearchOnTheFullListTests(TestCase):
    """The list that ships with the site: universities, colleges and Osh schools."""

    def names(self, query, limit=3):
        return [org.name for org in search_institutions(query, limit)]

    def test_list_is_loaded(self):
        kinds = Organization.objects.filter(kind__in=Organization.INSTITUTION_KINDS)
        self.assertGreater(kinds.filter(kind='university').count(), 60)
        self.assertGreater(kinds.filter(kind='college').count(), 100)
        self.assertGreater(kinds.filter(kind='school').count(), 20)
        self.assertFalse(kinds.filter(slug='').exists())
        self.assertFalse(kinds.exclude(slug__regex=r'^[a-z0-9-]+$').exists())

    def test_well_known_abbreviations(self):
        for query, part in (('ОшГУ', 'Ошский государственный университет'), ('КРСУ', 'Славянский'),
                            ('БГУ', 'Бишкекский государственный'), ('КНУ', 'национальный университет'),
                            ('КГТУ', 'технический университет'), ('АУЦА', 'Американский'), ('манас', 'Манас'),
                            ('jiue', 'Ошский государственный университет'), ('ala too', 'Ала-Тоо')):
            self.assertIn(part, self.names(query, 1)[0], query)

    def test_osh_school_by_number(self):
        self.assertIn('№5 ', self.names('школа 5 ош', 1)[0])
        self.assertIn('№50', self.names('гимназия 50', 1)[0])

    def test_colleges_are_found(self):
        self.assertTrue(any('колледж' in name.lower() for name in self.names('медицинский колледж ош', 5)))


@override_settings(LANGUAGE_CODE='ru')
class PickerEndpointTests(TestCase):
    def test_returns_matches_as_json(self):
        data = self.client.get(reverse('institution_select2'), {'term': 'ошгу'}).json()
        self.assertFalse(data['more'])
        self.assertTrue(data['results'])
        self.assertIn('Ошский государственный университет', data['results'][0]['text'])

    def test_empty_term_gives_nothing(self):
        self.assertEqual(self.client.get(reverse('institution_select2'), {'term': ''}).json()['results'], [])


@override_settings(LANGUAGE_CODE='ru')
class ProfileSchoolTests(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        self.user = create_user(username='pupil')
        self.profile = self.user.profile
        self.client.force_login(self.user)
        self.oshsu = Organization.objects.get(name='Ошский государственный университет')
        self.krsu = Organization.objects.filter(aliases__contains='КРСУ', kind='university').first()

    def post(self, **extra):
        data = {'timezone': self.profile.timezone, 'language': self.profile.language_id, 'ace_theme': 'auto',
                'site_theme': 'auto', 'about': '', 'user_script': '', 'math_engine': 'auto', 'school_ui': 'True'}
        data.update(extra)
        response = self.client.post(reverse('user_edit_profile'), data)
        self.profile.refresh_from_db()
        return response

    def schools(self):
        return list(self.profile.organizations.filter(kind__in=Organization.INSTITUTION_KINDS))

    def test_settings_page_has_the_picker(self):
        page = self.client.get(reverse('user_edit_profile'))
        self.assertContains(page, 'name="school"')
        self.assertContains(page, 'name="school_missing"')
        self.assertContains(page, reverse('institution_select2'))
        self.assertContains(page, 'Моей школы или вуза нет в списке')

    def test_picking_from_the_list_joins_and_shows_the_name(self):
        self.assertEqual(self.post(school=self.oshsu.pk).status_code, 302)
        self.assertEqual(self.schools(), [self.oshsu])
        self.assertEqual(self.profile.institution, self.oshsu.name)

    def test_picking_another_replaces_the_first(self):
        self.post(school=self.oshsu.pk)
        self.post(school=self.krsu.pk)
        self.assertEqual(self.schools(), [self.krsu])
        self.assertEqual(self.profile.institution, self.krsu.name)

    def test_page_opens_with_the_picked_one(self):
        self.post(school=self.oshsu.pk)
        page = self.client.get(reverse('user_edit_profile')).content.decode()
        self.assertIn('value="%d" selected' % self.oshsu.pk, page)

    def test_not_in_the_list_makes_one_request(self):
        self.assertEqual(self.post(school_missing='on', institution='Лицей «Келечек»', school_city='Узген',
                                   school_kind='school').status_code, 302)
        self.assertEqual(self.profile.institution, 'Лицей «Келечек»')
        self.assertEqual(self.schools(), [])
        request = InstitutionRequest.objects.get(profile=self.profile)
        self.assertEqual((request.name, request.city, request.kind, request.status),
                         ('Лицей «Келечек»', 'Узген', 'school', 'pending'))
        self.post(school_missing='on', institution='Лицей Келечек', school_city='Узген', school_kind='school')
        self.assertEqual(InstitutionRequest.objects.filter(profile=self.profile).count(), 1)
        self.assertEqual(InstitutionRequest.objects.get(profile=self.profile).name, 'Лицей Келечек')
        page = self.client.get(reverse('user_edit_profile'))
        self.assertContains(page, 'Заявка ждёт проверки')

    def test_not_in_the_list_needs_a_name(self):
        response = self.post(school_missing='on', institution=' ')
        self.assertEqual(response.status_code, 200)
        self.assertIn('institution', response.context['form'].errors)
        self.assertFalse(InstitutionRequest.objects.exists())

    def test_finding_it_later_closes_the_request(self):
        self.post(school_missing='on', institution='Ошский гос университет')
        self.post(school=self.oshsu.pk)
        self.assertFalse(InstitutionRequest.objects.filter(profile=self.profile, status='pending').exists())
        self.assertEqual(self.schools(), [self.oshsu])

    def test_clearing_leaves_the_place(self):
        self.post(school=self.oshsu.pk)
        self.post()
        self.assertEqual(self.schools(), [])
        self.assertEqual(self.profile.institution, '')

    def test_a_form_without_the_picker_keeps_the_typed_name(self):
        data = {'timezone': self.profile.timezone, 'language': self.profile.language_id, 'ace_theme': 'auto',
                'site_theme': 'auto', 'about': '', 'user_script': '', 'math_engine': 'auto', 'institution': 'Школа 7'}
        self.client.post(reverse('user_edit_profile'), data)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.institution, 'Школа 7')
        self.assertFalse(InstitutionRequest.objects.exists())

    def test_groups_keep_working_next_to_the_school(self):
        group = Organization.objects.create(name='Кружок', slug='kruzhok', short_name='Кружок', about='x', is_open=True)
        self.post(school=self.oshsu.pk, organizations=[group.pk])
        self.assertEqual(set(self.profile.organizations.all()), {group, self.oshsu})
        self.post(school=self.oshsu.pk, organizations=[group.pk])
        self.assertEqual(set(self.profile.organizations.all()), {group, self.oshsu})

    def test_places_of_study_are_not_in_the_groups_list(self):
        form = ProfileForm(instance=self.profile, user=self.user)
        if 'organizations' in form.fields:
            self.assertFalse(form.fields['organizations'].queryset.filter(
                kind__in=Organization.INSTITUTION_KINDS).exists())

    def test_school_does_not_count_toward_the_group_limit(self):
        groups = [Organization.objects.create(name='Группа %d' % i, slug='g%d' % i, short_name='g%d' % i, about='x',
                                              is_open=True) for i in range(settings.DMOJ_USER_MAX_ORGANIZATION_COUNT)]
        response = self.post(school=self.oshsu.pk, organizations=','.join(str(group.pk) for group in groups))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.profile.organizations.count(), len(groups) + 1)


@override_settings(LANGUAGE_CODE='ru')
class RegistrationAndListTests(TestCase):
    def test_registration_does_not_offer_hundreds_of_schools(self):
        from judge.views.register import CustomRegistrationForm
        form = CustomRegistrationForm()
        if 'organizations' in form.fields:
            self.assertFalse(form.fields['organizations'].queryset.filter(
                kind__in=Organization.INSTITUTION_KINDS).exists())

    def test_organizations_page_shows_a_school_once_someone_is_there(self):
        oshsu = Organization.objects.get(name='Ошский государственный университет')
        page = self.client.get(reverse('organization_list')).content.decode()
        self.assertNotIn(oshsu.name, page)
        create_user(username='member').profile.organizations.add(oshsu)
        page = self.client.get(reverse('organization_list')).content.decode()
        self.assertIn(oshsu.name, page)

    def test_joining_a_school_from_its_page_sets_the_profile(self):
        user = create_user(username='joiner')
        self.client.force_login(user)
        oshsu = Organization.objects.get(name='Ошский государственный университет')
        krsu = Organization.objects.filter(aliases__contains='КРСУ', kind='university').first()
        user.profile.organizations.add(krsu)
        self.client.post(reverse('join_organization', args=[oshsu.pk, oshsu.slug]))
        user.profile.refresh_from_db()
        self.assertEqual(list(user.profile.organizations.all()), [oshsu])
        self.assertEqual(user.profile.institution, oshsu.name)


@override_settings(LANGUAGE_CODE='ru')
class AdminRequestTests(TestCase):
    def setUp(self):
        self.admin = create_user(username='head', is_superuser=True, is_staff=True)
        self.client.force_login(self.admin)
        self.pupil = create_user(username='kid').profile
        self.oshsu = Organization.objects.get(name='Ошский государственный университет')

    def act(self, action, *requests):
        return self.client.post(reverse('admin:judge_institutionrequest_changelist'), {
            'action': action, '_selected_action': [request.pk for request in requests]})

    def test_list_page_opens(self):
        InstitutionRequest.objects.create(profile=self.pupil, name='Лицей Келечек', city='Узген')
        page = self.client.get(reverse('admin:judge_institutionrequest_changelist'))
        self.assertContains(page, 'Лицей Келечек')

    def test_add_as_new_creates_and_moves_the_person(self):
        request = InstitutionRequest.objects.create(profile=self.pupil, name='Лицей Келечек', city='Узген',
                                                    kind='school')
        self.act('approve_as_new', request)
        org = Organization.objects.get(name='Лицей Келечек')
        self.assertEqual((org.kind, org.city, org.slug), ('school', 'Узген', 'litsey-kelechek'))
        self.pupil.refresh_from_db()
        self.assertIn(org, self.pupil.organizations.all())
        self.assertEqual(self.pupil.institution, 'Лицей Келечек')
        request.refresh_from_db()
        self.assertEqual((request.status, request.organization), ('approved', org))

    def test_merge_moves_into_the_chosen_one(self):
        request = InstitutionRequest.objects.create(profile=self.pupil, name='ошгу фмит', organization=self.oshsu)
        empty = InstitutionRequest.objects.create(profile=create_user(username='kid2').profile, name='???')
        self.act('merge_into_chosen', request, empty)
        self.pupil.refresh_from_db()
        self.assertEqual(self.pupil.institution, self.oshsu.name)
        self.assertIn(self.oshsu, self.pupil.organizations.all())
        request.refresh_from_db()
        empty.refresh_from_db()
        self.assertEqual((request.status, empty.status), ('merged', 'pending'))

    def test_reject(self):
        request = InstitutionRequest.objects.create(profile=self.pupil, name='abc')
        self.act('reject', request)
        request.refresh_from_db()
        self.assertEqual(request.status, 'rejected')

    def test_registered_in_admin(self):
        self.assertIn(InstitutionRequest, site._registry)


class OldNamesProposalTests(TestCase):
    """Old typed names become pending requests with a suggestion; nobody is moved."""

    def test_old_names_become_suggestions_only(self):
        typed = create_user(username='typed').profile
        typed.institution = 'ОшГУ'
        typed.save()
        empty = create_user(username='empty').profile
        migration = import_module('judge.migrations.0220_institution_old_names')
        migration.propose(apps, None)
        request = InstitutionRequest.objects.get(profile=typed)
        self.assertTrue(request.from_old_profile)
        self.assertEqual(request.status, 'pending')
        self.assertEqual(request.organization.name, 'Ошский государственный университет')
        typed.refresh_from_db()
        self.assertEqual(typed.institution, 'ОшГУ')
        self.assertFalse(typed.organizations.exists())
        self.assertFalse(InstitutionRequest.objects.filter(profile=empty).exists())
        migration.propose(apps, None)
        self.assertEqual(InstitutionRequest.objects.filter(profile=typed).count(), 1)
