"""Reactions of the study features to events elsewhere on the site."""
from judge.utils import achievements, daily


def submission_graded(submission):
    daily.on_graded(submission)
    if submission.result == 'AC' and submission.case_points >= submission.case_total:
        achievements.evaluate(submission.user)
