"""Демо-данные для показа: python manage.py seed_demo

Создаёт группу, трёх пользователей с разными ролями, предметы и дедлайны со сроками от текущей даты.
Пароль у всех демо-пользователей: focus12345 (только для локального запуска).
"""
import random
from datetime import datetime, time, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import Profile
from planner.services import semester_bounds
from planner.models import Comment, Completion, Deadline, Notification, PersonalTask, StudyGroup, Subject

PASSWORD = 'focus12345'


class Command(BaseCommand):
    help = 'Заполняет базу демо-данными FocusStudy'

    def handle(self, *args, **options):
        group, _ = StudyGroup.objects.get_or_create(name='ВТиПО-24-2', defaults={'join_code': 'VTIPO242'})

        def make(username, first, last, role, grp=group):
            user, created = User.objects.get_or_create(username=username, defaults={'first_name': first, 'last_name': last})
            if created:
                user.set_password(PASSWORD)
                user.save()
            user.profile.role = role
            user.profile.group = grp
            user.profile.save()
            return user

        headman = make('starosta', 'Староста', 'Демо', Profile.Role.HEADMAN)
        student = make('student', 'Студент', 'Демо', Profile.Role.STUDENT)
        student2 = make('student2', 'Второй', 'Студент', Profile.Role.STUDENT)
        # Преподаватель не состоит в группе: он подключает группы к своему предмету по коду
        teacher = make('teacher', 'Преподаватель', 'Демо', Profile.Role.TEACHER, None)

        subjects = {}
        for name, color in [('Компьютерные сети', '#2FA8E8'), ('UI/UX дизайн', '#F062C0'),
                            ('Backend на Django', '#7B6CF6'), ('Data Science', '#1FBF8A')]:
            s, _ = Subject.objects.get_or_create(group=group, name=name, defaults={'color': color})
            subjects[name] = s
        subjects['Backend на Django'].teacher = teacher
        subjects['Backend на Django'].save()

        now = timezone.now().replace(minute=0, second=0, microsecond=0)
        plan = [
            ('Лабораторная №10: OSPF', 'Компьютерные сети', 'lab', now + timedelta(hours=5), 'high', headman),
            ('Проектный экзамен: материалы', 'UI/UX дизайн', 'project', now + timedelta(days=3), 'high', headman),
            ('Мини-проект на Django', 'Backend на Django', 'project', now + timedelta(days=6), 'high', teacher),
            ('Тест по моделям Django', 'Backend на Django', 'test', now + timedelta(days=1, hours=2), 'mid', teacher),
            ('Отчёт по Data Science', 'Data Science', 'essay', now + timedelta(days=10), 'low', headman),
            ('СРС по DHCP', 'Компьютерные сети', 'lab', now - timedelta(days=2), 'mid', headman),
        ]
        for title, subj, kind, due, prio, author in plan:
            Deadline.objects.get_or_create(group=group, title=title, defaults={
                'subject': subjects[subj], 'kind': kind, 'due_at': due, 'priority': prio, 'created_by': author,
                'description': 'Демо-запись для показа работы приложения.'})

        first = Deadline.objects.get(group=group, title='Тест по моделям Django')
        Completion.objects.get_or_create(deadline=first, student=student2)
        Completion.objects.get_or_create(deadline=first, student=student)

        # История семестра: прошедшие сроки и отметки о сдаче, чтобы графики было на чём показать
        rng = random.Random(242)
        today = timezone.localdate()
        start, _ = semester_bounds(today)
        last_day = today - timedelta(days=4)
        history = [
            ('Компьютерные сети', 'lab', [f'Лабораторная №{i}' for i in range(1, 10)]),
            ('UI/UX дизайн', 'other', [f'Практика по UI/UX №{i}' for i in range(1, 7)]),
            ('Backend на Django', 'lab', [f'Практика по Django №{i}' for i in range(1, 7)]),
            ('Data Science', 'essay', [f'Задание по Data Science №{i}' for i in range(1, 6)]),
        ]
        for shift, (subj, kind, titles) in enumerate(history):
            first_day = start + timedelta(days=7 + shift * 2)
            span = max(1, (last_day - first_day).days)
            for i, title in enumerate(titles):
                day = first_day + timedelta(days=round(span * i / (len(titles) - 1)))
                due = timezone.make_aware(datetime.combine(min(day, last_day), time(20, 0)))
                d, _ = Deadline.objects.get_or_create(group=group, title=title, defaults={
                    'subject': subjects[subj], 'kind': kind, 'due_at': due, 'priority': 'mid',
                    'created_by': teacher if subj == 'Backend на Django' else headman,
                    'description': 'Демо-запись: прошедший срок для истории сдач.'})
                for user, miss in ((student, 0), (student2, 0.12), (headman, 0.06)):
                    skip, late = rng.random() < miss, rng.random() < 0.1
                    hours = rng.randint(2, 40) if late else -rng.randint(1, 120)
                    if not skip:
                        Completion.objects.get_or_create(deadline=d, student=user, defaults={
                            'done_at': min(d.due_at + timedelta(hours=hours), timezone.now())})

        PersonalTask.objects.get_or_create(owner=student, title='Повторить миграции перед тестом',
                                           defaults={'subject': subjects['Backend на Django'],
                                                     'due_at': now + timedelta(hours=20), 'priority': 'mid'})
        PersonalTask.objects.get_or_create(owner=student, title='Купить тетрадь', defaults={'priority': 'low'})

        project = Deadline.objects.get(group=group, title='Мини-проект на Django')
        if not project.comments.exists():
            Comment.objects.create(deadline=project, author=student, text='Можно делать проект вдвоём?')
            Comment.objects.create(deadline=project, author=teacher, text='Да, но в отчёте укажите вклад каждого.')
        if not Notification.objects.filter(user=student).exists():
            Notification.objects.create(user=student, link=f'/deadlines/{project.pk}/',
                                        text='Новый дедлайн по предмету «Backend на Django»: Мини-проект на Django')
            Notification.objects.create(user=student, link=f'/deadlines/{project.pk}/#comments',
                                        text='Преподаватель Демо ответил на вопрос про «Мини-проект на Django»')

        # Вторая группа того же преподавателя, чтобы было видно «Мои группы»
        group2, _ = StudyGroup.objects.get_or_create(name='ВТиПО-24-1', defaults={'join_code': 'VTIPO241'})
        make('starosta2', 'Алия', 'Ахметова', Profile.Role.HEADMAN, group2)
        g2_students = [make('student3', 'Данияр', 'Серикбаев', Profile.Role.STUDENT, group2),
                       make('student4', 'Мадина', 'Каримова', Profile.Role.STUDENT, group2)]
        django2, _ = Subject.objects.get_or_create(group=group2, name='Backend на Django',
                                                   defaults={'color': '#7B6CF6', 'teacher': teacher})
        for title, due, done in [('Практика по Django №1', now - timedelta(days=9), True),
                                 ('Практика по Django №2', now - timedelta(days=2), False),
                                 ('Мини-проект на Django', now + timedelta(days=6), False)]:
            d2, _ = Deadline.objects.get_or_create(group=group2, title=title, defaults={
                'subject': django2, 'kind': 'lab', 'due_at': due, 'priority': 'mid', 'created_by': teacher,
                'description': 'Демо-запись для показа работы приложения.'})
            if done:
                for u in g2_students:
                    Completion.objects.get_or_create(deadline=d2, student=u, defaults={'done_at': due - timedelta(hours=5)})
        Completion.objects.get_or_create(deadline=Deadline.objects.get(group=group2, title='Практика по Django №2'),
                                         student=g2_students[0], defaults={'done_at': now - timedelta(days=1)})

        self.stdout.write(self.style.SUCCESS(
            f'Готово. Группа {group} (код {group.join_code}). Логины: starosta, teacher, starosta2, student, student2, student3, student4; пароль: {PASSWORD}'))
