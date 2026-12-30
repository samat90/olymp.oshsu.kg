"""Menu items of the "Learning" drop-down, used by several migrations (not a migration itself)."""
from django.db.models import F

PARENT_REGEX = '^/(courses|daily|cards|ort|classes|achievements)'


def make_learning_menu(items):
    """Turns the "Courses" item into the "Learning" drop-down with "Courses" as its first entry."""
    if items.filter(key='learn', parent=None).exists():
        return items.get(key='learn', parent=None)
    parent = items.filter(key='courses', parent=None).first()
    if parent is None:
        return None
    parent.key, parent.label, parent.regex = 'learn', 'Learning', PARENT_REGEX
    parent.lft, parent.rght, parent.level = 1, 2, 0
    parent.save()
    add_item(items, 'courses', 'Courses', '/courses/', '^/courses')
    return items.get(id=parent.id)


def add_item(items, key, label, path, regex):
    """Appends an entry to the "Learning" drop-down."""
    parent = items.filter(key='learn', parent=None).first()
    if parent is None or items.filter(key=key).exists():
        return
    children = items.filter(parent=parent)
    count = children.count()
    left = 2 + 2 * count
    items.create(order=count + 1, key=key, label=label, path=path, regex=regex, parent=parent,
                 tree_id=parent.tree_id, level=1, lft=left, rght=left + 1)
    items.filter(id=parent.id).update(rght=F('rght') + 2)


def remove_item(items, key):
    parent = items.filter(key='learn', parent=None).first()
    if parent is None:
        return
    items.filter(key=key, parent=parent).delete()
    for number, child in enumerate(items.filter(parent=parent).order_by('lft')):
        items.filter(id=child.id).update(lft=2 + 2 * number, rght=3 + 2 * number, order=number + 1)
    items.filter(id=parent.id).update(rght=2 + 2 * items.filter(parent=parent).count())


def move_item(items, key, position):
    """Puts an entry of the "Learning" drop-down at the given place (1 is the first)."""
    parent = items.filter(key='learn', parent=None).first()
    if parent is None:
        return
    children = list(items.filter(parent=parent).order_by('lft'))
    moving = [child for child in children if child.key == key]
    if not moving:
        return
    children.remove(moving[0])
    children.insert(max(position - 1, 0), moving[0])
    for number, child in enumerate(children):
        items.filter(id=child.id).update(lft=2 + 2 * number, rght=3 + 2 * number, order=number + 1)
