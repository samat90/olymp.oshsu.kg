import re

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from mptt.fields import TreeForeignKey
from mptt.models import MPTTModel

from judge.models.profile import Profile

__all__ = ['MiscConfig', 'SiteTheme', 'validate_regex', 'NavigationBar', 'BlogPost']


class MiscConfig(models.Model):
    key = models.CharField(max_length=30, verbose_name=_('key'), db_index=True)
    value = models.TextField(verbose_name=_('value'), blank=True)

    def __str__(self):
        return self.key

    class Meta:
        verbose_name = _('configuration item')
        verbose_name_plural = _('miscellaneous configuration')


MONTHS = [(i, i) for i in range(1, 13)]
DAYS = [(i, i) for i in range(1, 32)]
DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
color_validator = RegexValidator(r'^#[0-9a-fA-F]{6}$', _('Цвет в виде #1e3a5f.'))


class SiteTheme(models.Model):
    """How the site looks (judge/utils/new_year.py): colours of the menu bar, the footer and the accent, and the
    New Year decorations by dates every year, always or never. One row."""
    AUTO, ON, OFF = 'auto', 'on', 'off'
    MODES = ((AUTO, _('По датам каждый год')), (ON, _('Всегда включена')), (OFF, _('Выключена')))

    header_color = models.CharField(max_length=7, blank=True, validators=[color_validator],
                                    verbose_name=_('Цвет шапки'))
    footer_color = models.CharField(max_length=7, blank=True, validators=[color_validator],
                                    verbose_name=_('Цвет футера'))
    accent_color = models.CharField(max_length=7, blank=True, validators=[color_validator],
                                    verbose_name=_('Цвет акцента'))
    mode = models.CharField(max_length=4, choices=MODES, default=AUTO, verbose_name=_('Режим'))
    start_day = models.PositiveSmallIntegerField(choices=DAYS, default=15, verbose_name=_('С (день)'))
    start_month = models.PositiveSmallIntegerField(choices=MONTHS, default=12, verbose_name=_('С (месяц)'))
    end_day = models.PositiveSmallIntegerField(choices=DAYS, default=10, verbose_name=_('По (день)'))
    end_month = models.PositiveSmallIntegerField(choices=MONTHS, default=1, verbose_name=_('По (месяц)'))
    garland = models.BooleanField(default=True, verbose_name=_('Гирлянда'))
    snow = models.BooleanField(default=True, verbose_name=_('Снег'))

    COLORS = ('header_color', 'footer_color', 'accent_color')
    DEFAULT_COLORS = {'header_color': '#1e3a5f', 'footer_color': '#ffffff', 'accent_color': '#4c8dff'}

    class Meta:
        verbose_name = _('Оформление сайта')
        verbose_name_plural = _('Оформление сайта')

    def __str__(self):
        return str(_('Оформление сайта'))

    def clean(self):
        for day, month, field in ((self.start_day, self.start_month, 'start_day'),
                                  (self.end_day, self.end_month, 'end_day')):
            if day and month and day > DAYS_IN_MONTH[month - 1]:
                raise ValidationError({field: _('В этом месяце нет такого дня.')})
        from judge.utils.new_year import COLOR, white_text_readable
        if COLOR.match(self.header_color or '') and not white_text_readable(self.header_color):
            raise ValidationError({'header_color': _('Слишком светлый: текст меню будет плохо виден.')})

    def reset(self):
        """Everything back to how the site looks out of the box."""
        for field in self._meta.concrete_fields:
            if not field.primary_key:
                setattr(self, field.attname, field.get_default())

    def save(self, *args, **kwargs):
        for field in self.COLORS:
            setattr(self, field, (getattr(self, field) or '').strip().lower())
        super().save(*args, **kwargs)
        from judge.utils.new_year import forget
        forget()


def validate_regex(regex):
    try:
        re.compile(regex, re.VERBOSE)
    except re.error as e:
        raise ValidationError(_('Invalid regex: %s') % e.message)


class NavigationBar(MPTTModel):
    class Meta:
        verbose_name = _('navigation item')
        verbose_name_plural = _('navigation bar')

    class MPTTMeta:
        order_insertion_by = ['order']

    order = models.PositiveIntegerField(db_index=True, verbose_name=_('order'))
    key = models.CharField(max_length=10, unique=True, verbose_name=_('identifier'))
    label = models.CharField(max_length=20, verbose_name=_('label'))
    path = models.CharField(max_length=255, verbose_name=_('link path'))
    regex = models.TextField(verbose_name=_('highlight regex'), validators=[validate_regex])
    parent = TreeForeignKey('self', verbose_name=_('parent item'), null=True, blank=True,
                            related_name='children', on_delete=models.CASCADE)

    def __str__(self):
        return self.label

    @property
    def pattern(self, cache={}):
        # A cache with a bad policy is an alias for memory leak
        # Thankfully, there will never be too many regexes to cache.
        if self.regex in cache:
            return cache[self.regex]
        else:
            pattern = cache[self.regex] = re.compile(self.regex, re.VERBOSE)
            return pattern


class BlogPost(models.Model):
    title = models.CharField(verbose_name=_('post title'), max_length=100)
    authors = models.ManyToManyField(Profile, verbose_name=_('authors'), blank=True)
    slug = models.SlugField(verbose_name=_('slug'))
    visible = models.BooleanField(verbose_name=_('public visibility'), default=False)
    sticky = models.BooleanField(verbose_name=_('sticky'), default=False)
    publish_on = models.DateTimeField(verbose_name=_('publish after'))
    content = models.TextField(verbose_name=_('post content'))
    summary = models.TextField(verbose_name=_('post summary'), blank=True)
    og_image = models.CharField(verbose_name=_('OpenGraph image'), default='', max_length=150, blank=True)

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('blog_post', args=(self.id, self.slug))

    def can_see(self, user):
        if self.visible and self.publish_on <= timezone.now():
            return True
        return self.is_editable_by(user)

    def is_editable_by(self, user):
        if not user.is_authenticated:
            return False
        if user.has_perm('judge.edit_all_post'):
            return True
        return user.has_perm('judge.change_blogpost') and self.authors.filter(id=user.profile.id).exists()

    class Meta:
        permissions = (
            ('edit_all_post', _('Edit all posts')),
            ('change_post_visibility', _('Edit post visibility')),
        )
        verbose_name = _('blog post')
        verbose_name_plural = _('blog posts')
