"""The order in which the bridge gives solutions to the judges: a smaller number goes first.

Only solutions of problems go to the judges: olympiads, practice (problems of courses included) and rechecks.
Quizzes and the checking of written course work never stand in this queue.
"""
CONTEST_SUBMISSION_PRIORITY = 0  # sent from an olympiad the user takes part in (live, virtual or as a spectator)
DEFAULT_PRIORITY = 1
REJUDGE_PRIORITY = 2  # from here on a solution never takes the last free judge
BATCH_REJUDGE_PRIORITY = 3


def submission_priority(in_contest, rejudge=False, batch_rejudge=False):
    if batch_rejudge:
        return BATCH_REJUDGE_PRIORITY
    if rejudge:
        return REJUDGE_PRIORITY
    return CONTEST_SUBMISSION_PRIORITY if in_contest else DEFAULT_PRIORITY
