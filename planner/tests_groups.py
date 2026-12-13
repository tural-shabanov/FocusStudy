"""Группы преподавателя, карточка студента, ведомость в Excel, прогресс в списках."""
from datetime import timedelta
from io import BytesIO

from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from accounts.models import Profile

from .models import Completion, Deadline, Notification, Subject
from .tests import BaseData


class TeacherGroupsTests(BaseData):
    def test_teacher_sees_my_groups(self):
        self.client.force_login(self.teacher)
        r = self.client.get(reverse('planner:group'))
        self.assertContains(r, 'Мои группы')
        self.assertContains(r, 'ВТиПО-24-2')  # там у него предмет Django
        self.assertNotContains(r, 'ВТиПО-24-1')

    def test_connect_group_by_code_creates_subject_and_notifies_headman(self):
        self.client.force_login(self.teacher)
        r = self.client.post(reverse('planner:group_connect'),
                             {'join_code': 'vtipo241', 'subject': 'Алгоритмы', 'color': '#2FA8E8'})
        s = Subject.objects.get(group=self.g2, name='Алгоритмы')
        self.assertEqual(s.teacher, self.teacher)
        self.assertRedirects(r, reverse('planner:group_detail', args=[self.g2.pk]))

    def test_connect_takes_free_subject_of_group(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse('planner:group_connect'), {'join_code': 'VTIPO242', 'subject': 'сети', 'color': '#000000'})
        self.net.refresh_from_db()
        self.assertEqual(self.net.teacher, self.teacher)
        self.assertTrue(Notification.objects.filter(user=self.headman, text__contains='подключился').exists())

    def test_connect_wrong_code_and_busy_subject(self):
        self.client.force_login(self.teacher)
        r = self.client.post(reverse('planner:group_connect'), {'join_code': 'NOPE', 'subject': 'X', 'color': '#000000'})
        self.assertContains(r, 'Группа с таким кодом не найдена.')
        r = self.client.post(reverse('planner:group_connect'), {'join_code': 'VTIPO242', 'subject': 'Django', 'color': '#000000'})
        self.assertContains(r, 'Вы уже ведёте')

    def test_headman_cannot_use_connect(self):
        self.client.force_login(self.headman)
        self.assertEqual(self.client.get(reverse('planner:group_connect')).status_code, 404)

    def test_group_detail_only_for_own_groups(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('planner:group_detail', args=[self.g1.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('planner:group_detail', args=[self.g2.pk])).status_code, 404)

    def test_unlink_subject(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse('planner:subject_unlink', args=[self.django.pk]))
        self.django.refresh_from_db()
        self.assertIsNone(self.django.teacher)


class StudentCardTests(BaseData):
    def test_headman_sees_statuses(self):
        past = Deadline.objects.create(group=self.g1, subject=self.net, title='Старая лаба',
                                       due_at=timezone.now() - timedelta(days=3))
        Completion.objects.create(deadline=past, student=self.student, done_at=past.due_at + timedelta(hours=2))
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:student_card', args=[self.student.profile.pk]))
        self.assertContains(r, 'с опозданием')
        self.assertContains(r, 'ещё не срок')
        self.assertEqual(r.context['summary']['late'], 1)

    def test_card_of_other_group_hidden(self):
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:student_card', args=[self.other.profile.pk]))
        self.assertEqual(r.status_code, 404)

    def test_no_card_for_teacher_profile(self):
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:student_card', args=[self.teacher.profile.pk]))
        self.assertEqual(r.status_code, 404)


class ExportTests(BaseData):
    def test_headman_downloads_xlsx(self):
        Completion.objects.create(deadline=self.d1, student=self.student)
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:stats_export'))
        self.assertEqual(r['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        wb = load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ['ВТиПО-24-2'])
        ws = wb.active
        self.assertEqual(ws['A1'].value, 'Студент')
        names = [ws.cell(row=i, column=1).value for i in range(2, ws.max_row + 1)]
        self.assertEqual(len(names), 2)  # студент и староста, без преподавателя
        self.assertIn('вовремя', [c.value for c in ws[3]] + [c.value for c in ws[2]])

    def test_student_cannot_export(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('planner:stats_export')).status_code, 403)


class ProgressTests(BaseData):
    def test_list_shows_how_many_submitted(self):
        Completion.objects.create(deadline=self.d1, student=self.student)
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:deadline_list'))
        self.assertContains(r, 'Сдали 1 из 2')
        self.assertNotContains(r, 'check static')
