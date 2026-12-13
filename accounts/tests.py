from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from planner.models import StudyGroup


class SignUpTests(TestCase):
    def setUp(self):
        self.group = StudyGroup.objects.create(name='ВТиПО-24-2', join_code='VTIPO242')

    def data(self, code='', role='student', group_name=''):
        return {'username': 'aruzhan', 'first_name': 'Аружан', 'last_name': 'Тестовая', 'role': role,
                'password1': 'Sloznyi-parol-77', 'password2': 'Sloznyi-parol-77', 'join_code': code,
                'group_name': group_name}

    def test_signup_with_valid_code_joins_group(self):
        r = self.client.post(reverse('accounts:signup'), self.data('vtipo242'))
        # После регистрации студент попадает на экран с подсказкой про приложение
        self.assertRedirects(r, reverse('planner:dashboard'), fetch_redirect_response=False)
        self.assertEqual(User.objects.get(username='aruzhan').profile.group, self.group)

    def test_signup_with_wrong_code_fails(self):
        r = self.client.post(reverse('accounts:signup'), self.data('WRONG1'))
        self.assertContains(r, 'Группа с таким кодом не найдена.')
        self.assertFalse(User.objects.filter(username='aruzhan').exists())

    def test_login_page_opens(self):
        self.assertEqual(self.client.get(reverse('accounts:login')).status_code, 200)

    def test_headman_creates_group_with_code(self):
        r = self.client.post(reverse('accounts:signup'), self.data(role='headman', group_name='ВТиПО-24-3'))
        self.assertRedirects(r, reverse('planner:group'))
        p = User.objects.get(username='aruzhan').profile
        self.assertEqual(p.role, 'headman')
        self.assertEqual(p.group.name, 'ВТиПО-24-3')
        self.assertRegex(p.group.join_code, r'^[A-F0-9]{8}$')

    def test_headman_cannot_take_existing_group_name(self):
        r = self.client.post(reverse('accounts:signup'), self.data(role='headman', group_name='втипо-24-2'))
        self.assertContains(r, 'Группа с таким названием уже есть')
        self.assertEqual(StudyGroup.objects.count(), 1)

    def test_teacher_signs_up_without_group(self):
        r = self.client.post(reverse('accounts:signup'), self.data(role='teacher'))
        self.assertRedirects(r, reverse('planner:group'))
        p = User.objects.get(username='aruzhan').profile
        self.assertEqual(p.role, 'teacher')
        self.assertIsNone(p.group)

    def test_student_needs_code(self):
        r = self.client.post(reverse('accounts:signup'), self.data(role='student'))
        self.assertContains(r, 'Введите код группы.')
