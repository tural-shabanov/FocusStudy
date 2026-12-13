from datetime import timedelta

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile

from .models import Completion, Deadline, PersonalTask, StudyGroup, Subject


class BaseData(TestCase):
    """Две группы, у каждой свои пользователи, предметы и дедлайны."""

    @classmethod
    def setUpTestData(cls):
        cls.g1 = StudyGroup.objects.create(name='ВТиПО-24-2', join_code='VTIPO242')
        cls.g2 = StudyGroup.objects.create(name='ВТиПО-24-1', join_code='VTIPO241')
        cls.headman = cls.user('headman', Profile.Role.HEADMAN, cls.g1)
        cls.student = cls.user('student', Profile.Role.STUDENT, cls.g1)
        cls.other = cls.user('other', Profile.Role.STUDENT, cls.g2)
        cls.teacher = cls.user('teacher', Profile.Role.TEACHER, None)
        cls.net = Subject.objects.create(group=cls.g1, name='Сети', color='#2FA8E8')
        cls.django = Subject.objects.create(group=cls.g1, name='Django', color='#7B6CF6', teacher=cls.teacher)
        cls.math2 = Subject.objects.create(group=cls.g2, name='Матанализ', color='#1FBF8A')
        soon = timezone.now() + timedelta(days=2)
        cls.d1 = Deadline.objects.create(group=cls.g1, subject=cls.net, title='Лаба 10', due_at=soon, created_by=cls.headman)
        cls.d2 = Deadline.objects.create(group=cls.g2, subject=cls.math2, title='Тест', due_at=soon)

    @staticmethod
    def user(username, role, group):
        u = User.objects.create_user(username, password='pass-Strong-123')
        u.profile.role = role
        u.profile.group = group
        u.profile.save()
        return u


class ModelTests(BaseData):
    def test_profile_created_automatically(self):
        u = User.objects.create_user('new', password='pass-Strong-123')
        self.assertEqual(u.profile.role, Profile.Role.STUDENT)

    def test_subject_must_belong_to_same_group(self):
        d = Deadline(group=self.g1, subject=self.math2, title='Чужой предмет', due_at=timezone.now())
        with self.assertRaises(ValidationError):
            d.full_clean()

    def test_one_completion_per_student(self):
        Completion.objects.create(deadline=self.d1, student=self.student)
        with self.assertRaises(IntegrityError):
            Completion.objects.create(deadline=self.d1, student=self.student)

    def test_on_time_flag(self):
        late = Completion(deadline=self.d1, student=self.student, done_at=self.d1.due_at + timedelta(hours=1))
        self.assertFalse(late.on_time)

    def test_overdue(self):
        d = Deadline(group=self.g1, subject=self.net, title='Старый', due_at=timezone.now() - timedelta(days=1))
        self.assertTrue(d.is_overdue)


class AccessTests(BaseData):
    def test_anonymous_redirected_to_login(self):
        r = self.client.get(reverse('planner:dashboard'))
        self.assertRedirects(r, reverse('accounts:login') + '?next=/')

    def test_student_cannot_create_deadline(self):
        self.client.force_login(self.student)
        r = self.client.get(reverse('planner:deadline_create'))
        self.assertEqual(r.status_code, 403)

    def test_headman_creates_deadline_for_group(self):
        self.client.force_login(self.headman)
        due = (timezone.localtime() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')
        r = self.client.post(reverse('planner:deadline_create'), {
            'subject': self.net.pk, 'title': 'Курсовой проект', 'kind': 'project', 'due_at': due, 'priority': 'high'})
        d = Deadline.objects.get(title='Курсовой проект')
        self.assertRedirects(r, reverse('planner:deadline_detail', args=[d.pk]))
        self.assertEqual(d.group, self.g1)
        self.assertEqual(d.created_by, self.headman)

    def test_past_due_date_rejected(self):
        self.client.force_login(self.headman)
        past = (timezone.localtime() - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        r = self.client.post(reverse('planner:deadline_create'), {
            'subject': self.net.pk, 'title': 'Задним числом', 'kind': 'lab', 'due_at': past, 'priority': 'mid'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Срок сдачи не может быть в прошлом.')
        self.assertFalse(Deadline.objects.filter(title='Задним числом').exists())

    def test_headman_cannot_use_subject_of_other_group(self):
        self.client.force_login(self.headman)
        due = (timezone.localtime() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')
        r = self.client.post(reverse('planner:deadline_create'), {
            'subject': self.math2.pk, 'title': 'Чужая группа', 'kind': 'lab', 'due_at': due, 'priority': 'mid'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Deadline.objects.filter(title='Чужая группа').exists())

    def test_other_group_deadline_is_hidden(self):
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:deadline_detail', args=[self.d2.pk]))
        self.assertEqual(r.status_code, 404)

    def test_student_cannot_edit_or_delete(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('planner:deadline_update', args=[self.d1.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('planner:deadline_delete', args=[self.d1.pk])).status_code, 403)
        self.assertTrue(Deadline.objects.filter(pk=self.d1.pk).exists())

    def test_teacher_sees_only_own_subjects(self):
        own = Deadline.objects.create(group=self.g1, subject=self.django, title='Тест Django',
                                      due_at=timezone.now() + timedelta(days=1), created_by=self.teacher)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('planner:deadline_detail', args=[own.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('planner:deadline_detail', args=[self.d1.pk])).status_code, 404)

    def test_headman_marks_own_completion_in_cabinet(self):
        # Староста тоже студент группы: свою сдачу он может отметить и в кабинете
        self.client.force_login(self.headman)
        url = reverse('planner:deadline_toggle', args=[self.d1.pk])
        self.client.post(url)
        self.assertTrue(Completion.objects.filter(deadline=self.d1, student=self.headman).exists())
        self.client.post(url)
        self.assertFalse(Completion.objects.filter(deadline=self.d1, student=self.headman).exists())

    def test_student_has_no_cabinet(self):
        # Студенты работают через приложение: страницы кабинета им недоступны
        self.client.force_login(self.student)
        for name in ('planner:dashboard', 'planner:deadline_list', 'planner:calendar', 'planner:group',
                     'planner:notification_list'):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 403, name)
            self.assertContains(r, 'мобильным приложением', status_code=403)
        r = self.client.get(reverse('planner:deadline_detail', args=[self.d1.pk]))
        self.assertEqual(r.status_code, 403)

    def test_toggle_requires_post(self):
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:deadline_toggle', args=[self.d1.pk]))
        self.assertEqual(r.status_code, 405)

    def test_headman_sees_who_completed(self):
        Completion.objects.create(deadline=self.d1, student=self.student)
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:deadline_detail', args=[self.d1.pk]))
        self.assertContains(r, 'Кто сдал: 1 из 2')

    def test_subject_with_deadlines_cannot_be_deleted(self):
        self.client.force_login(self.headman)
        self.client.post(reverse('planner:subject_delete', args=[self.net.pk]))
        self.assertTrue(Subject.objects.filter(pk=self.net.pk).exists())


class ApiTests(BaseData):
    def setUp(self):
        self.api = APIClient()

    def test_requires_authentication(self):
        self.assertEqual(self.api.get('/api/deadlines/').status_code, 401)

    def test_lists_only_own_group(self):
        self.api.force_authenticate(self.student)
        titles = [d['title'] for d in self.api.get('/api/deadlines/').json()['results']]
        self.assertEqual(titles, ['Лаба 10'])

    def test_student_cannot_create(self):
        self.api.force_authenticate(self.student)
        r = self.api.post('/api/deadlines/', {'subject': self.net.pk, 'title': 'Нельзя',
                                              'due_at': (timezone.now() + timedelta(days=1)).isoformat()})
        self.assertEqual(r.status_code, 403)

    def test_headman_creates_and_validation_works(self):
        self.api.force_authenticate(self.headman)
        ok = self.api.post('/api/deadlines/', {'subject': self.net.pk, 'title': 'Эссе',
                                               'due_at': (timezone.now() + timedelta(days=1)).isoformat()})
        self.assertEqual(ok.status_code, 201)
        bad = self.api.post('/api/deadlines/', {'subject': self.net.pk, 'title': 'Э',
                                                'due_at': (timezone.now() - timedelta(days=1)).isoformat()})
        self.assertEqual(bad.status_code, 400)
        self.assertIn('title', bad.json())
        self.assertIn('due_at', bad.json())

    def test_done_action(self):
        self.api.force_authenticate(self.student)
        r = self.api.post(f'/api/deadlines/{self.d1.pk}/done/')
        self.assertEqual(r.status_code, 201)
        self.assertTrue(self.api.get(f'/api/deadlines/{self.d1.pk}/').json()['is_done'])
        self.assertEqual(self.api.delete(f'/api/deadlines/{self.d1.pk}/done/').status_code, 204)

    def test_tasks_are_private(self):
        PersonalTask.objects.create(owner=self.headman, title='Чужая')
        self.api.force_authenticate(self.student)
        self.api.post('/api/tasks/', {'title': 'Своя'})
        titles = [t['title'] for t in self.api.get('/api/tasks/').json()['results']]
        self.assertEqual(titles, ['Своя'])

    def test_token_login(self):
        r = self.api.post('/api/token/', {'username': 'student', 'password': 'pass-Strong-123'})
        self.assertEqual(r.status_code, 200)
        token = r.json()['token']
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(self.api.get('/api/me/').json()['role'], 'student')
