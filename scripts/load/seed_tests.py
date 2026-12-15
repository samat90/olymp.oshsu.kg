"""Creates a test for the load test of «Тесты»: 20 questions, guests may enter, 30 minutes.
FOR THE LAPTOP COPY ONLY. Never run this on the real server.

    python manage.py shell < scripts/load/seed_tests.py      # writes the code of the test to /tmp/load-test.code
"""
from django.contrib.auth.models import User
from judge.models import Exam, Language, Profile, Quiz, QuizOption, QuizQuestion as Question
from judge.models.exam import new_exam_code, new_exam_key
from judge.utils import exams
from judge.views.quiz_editor import new_key

user, _ = User.objects.get_or_create(username='loadteacher', defaults={'first_name': 'Нагрузка', 'last_name': 'Тест'})
profile = Profile.objects.filter(user=user).first() or Profile.objects.create(
    user=user, language=Language.objects.get(key='PY3'), timezone='Asia/Bishkek')
profile.is_teacher = True
profile.teacher_rights = ['tests']
profile.save()
pool = Quiz.objects.create(author=profile, title='Нагрузка', key=new_key(), purpose=Quiz.EXAM, access=Quiz.LINK)
for n in range(20):
    kind = (Question.SINGLE, Question.MULTI, Question.TRUEFALSE, Question.TEXT)[n % 4]
    question = Question.objects.create(quiz=pool, type=kind, order=n, text='Вопрос %d для нагрузки' % (n + 1),
                                       data={'answers': ['42']} if kind == Question.TEXT else {})
    if kind != Question.TEXT:
        for k in range(2 if kind == Question.TRUEFALSE else 4):
            QuizOption.objects.create(question=question, order=k, text='Вариант %d' % (k + 1), is_correct=k == 0)
cfg = exams.preset('control')
cfg.update(guests=True, access='link', duration=30, fullscreen=False, protection='soft', require_name=False)
exam = Exam.objects.create(author=profile, title='Нагрузочный тест', key=new_exam_key(), code=new_exam_code(),
                           pool=pool, kind='control', settings=cfg, is_open=True)
open('/tmp/load-test.code', 'w').write(exam.code)
print('test', exam.code)
