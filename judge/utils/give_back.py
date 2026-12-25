"""Points given back for course work handed in before the strict checks of 18.12.2026.

The recount of that day lowered old works and held back old solutions of course problems (copied, or typed in a
way that looks generated) and the model graded old answers that had counted with full points. Every such work and
solution keeps 70% of what it had: the rest the learner earns again. A certificate is not given for points given
back: judge.utils.course_logic.refresh asks for the pass mark without them.
"""
import datetime

SHARE = 70
# The strict checks went live with this deploy: work handed in before it was graded by the earlier rules.
OLD_BEFORE = datetime.datetime(2026, 12, 18, 10, 50, tzinfo=datetime.timezone.utc)
# From this deploy the model graded again the old answers that had counted with full points.
MODEL_RECHECK_FROM = datetime.datetime(2026, 12, 18, 7, 47, tzinfo=datetime.timezone.utc)


def floor(previous, maximum):
    """The points kept of `previous`, no more than the maximum."""
    return round(min(maximum, SHARE * (previous or 0) / 100), 2)


def is_old(work):
    return work.submitted is not None and work.submitted < OLD_BEFORE


def answered(work):
    return bool((work.text or '').strip() or work.file)


def lifted(work, grade, previous, maximum, signals=None):
    """(grade, signals) of an old work given back its share of `previous`, or None when nothing changes.
    `signals` are the ones to store, the work's own by default."""
    signals = dict((work.signals if signals is None else signals) or {})
    if (work.signals or {}).get('restored_from') is not None or not answered(work) or not is_old(work):
        return None
    new = floor(previous, maximum)
    if new <= (grade or 0):
        return None
    signals['restored_from'] = grade
    return new, signals


def earned(work):
    """The grade of a work without the points given back."""
    signals = work.signals if isinstance(work.signals, dict) else {}
    value = signals.get('restored_from')
    return work.grade if value is None else value
