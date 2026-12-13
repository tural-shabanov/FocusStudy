from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from planner.models import StudyGroup


class SignUpTests(TestCase):
    def setUp(self):
        self.group = StudyGroup.objects.create(name='ВТиПО-24-2', join_code='VTIPO242')

    def data(self, code):
        return {'username': 'aruzhan', 'first_name': 'Аружан', 'last_name': 'Тестовая',
                'password1': 'Sloznyi-parol-77', 'password2': 'Sloznyi-parol-77', 'join_code': code}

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
