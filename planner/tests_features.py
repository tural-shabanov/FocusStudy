"""Тесты дополнительных функций: файлы, уведомления, вопросы, группа, профиль, календарь, .ics, статистика."""
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile

from .models import Attachment, Comment, Completion, Deadline, Notification
from .tests import BaseData

TMP_MEDIA = tempfile.mkdtemp()
PDF = b'%PDF-1.4\n%test\n'


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class AttachmentTests(BaseData):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def upload(self, user, name, content):
        self.client.force_login(user)
        return self.client.post(reverse('planner:attachment_upload', args=[self.d1.pk]),
                                {'file': SimpleUploadedFile(name, content)}, follow=True)

    def test_headman_uploads_pdf(self):
        self.upload(self.headman, 'Методичка.pdf', PDF)
        att = Attachment.objects.get(deadline=self.d1)
        self.assertEqual(att.original_name, 'Методичка.pdf')
        self.assertNotIn('Методичка', att.file.name)  # на диске случайное имя

    def test_student_cannot_upload(self):
        self.client.force_login(self.student)
        r = self.client.post(reverse('planner:attachment_upload', args=[self.d1.pk]),
                             {'file': SimpleUploadedFile('a.pdf', PDF)})
        self.assertEqual(r.status_code, 403)

    def test_wrong_extension_rejected(self):
        r = self.upload(self.headman, 'virus.exe', b'MZ\x90\x00')
        self.assertContains(r, 'Можно загрузить PDF')
        self.assertFalse(Attachment.objects.exists())

    def test_spoofed_content_rejected(self):
        r = self.upload(self.headman, 'fake.pdf', b'<script>alert(1)</script>')
        self.assertContains(r, 'Содержимое файла не совпадает с его расширением.')
        self.assertFalse(Attachment.objects.exists())

    @override_settings(ATTACHMENT_MAX_SIZE=10)
    def test_too_big_rejected(self):
        r = self.upload(self.headman, 'big.pdf', PDF)
        self.assertContains(r, 'Файл больше')

    def test_download_only_for_group(self):
        self.upload(self.headman, 'task.pdf', PDF)
        att = Attachment.objects.get()
        self.client.force_login(self.student)
        r = self.client.get(reverse('planner:attachment_download', args=[att.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertIn('attachment', r['Content-Disposition'])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('planner:attachment_download', args=[att.pk])).status_code, 404)


class NotificationTests(BaseData):
    def test_new_deadline_notifies_group_except_author(self):
        self.client.force_login(self.headman)
        due = (timezone.localtime() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')
        self.client.post(reverse('planner:deadline_create'), {
            'subject': self.net.pk, 'title': 'Курсовая', 'kind': 'project', 'due_at': due, 'priority': 'mid'})
        self.assertTrue(Notification.objects.filter(user=self.student, text__contains='Курсовая').exists())
        self.assertFalse(Notification.objects.filter(user=self.headman).exists())
        self.assertFalse(Notification.objects.filter(user=self.other).exists())

    def test_due_change_notifies(self):
        self.client.force_login(self.headman)
        new_due = (timezone.localtime(self.d1.due_at) + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        self.client.post(reverse('planner:deadline_update', args=[self.d1.pk]), {
            'subject': self.net.pk, 'title': self.d1.title, 'kind': 'lab', 'due_at': new_due, 'priority': 'mid'})
        self.assertTrue(Notification.objects.filter(user=self.student, text__startswith='Срок').exists())

    def test_bell_counter_and_read_all(self):
        Notification.objects.create(user=self.headman, text='Тест', link='/')
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:dashboard'))
        self.assertContains(r, 'bell-count')
        self.client.post(reverse('planner:notification_read_all'))
        self.assertFalse(Notification.objects.filter(user=self.headman, is_read=False).exists())

    def test_cannot_open_foreign_notification(self):
        n = Notification.objects.create(user=self.student, text='Чужое')
        self.client.force_login(self.headman)
        self.assertEqual(self.client.get(reverse('planner:notification_open', args=[n.pk])).status_code, 404)

    def test_external_link_not_followed(self):
        n = Notification.objects.create(user=self.headman, text='Ссылка', link='//evil.example')
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:notification_open', args=[n.pk]))
        self.assertRedirects(r, reverse('planner:notification_list'))


class CommentTests(BaseData):
    """Студент задаёт вопрос из приложения (API), староста видит и отвечает в кабинете."""

    def setUp(self):
        self.api = APIClient()

    def test_student_asks_and_author_notified(self):
        self.api.force_authenticate(self.student)
        r = self.api.post(f'/api/deadlines/{self.d1.pk}/comments/', {'text': 'Можно сдать в PDF?'})
        self.assertEqual(r.status_code, 201)
        self.assertTrue(Notification.objects.filter(user=self.headman, text__contains='спрашивает').exists())

    def test_empty_comment_rejected(self):
        self.api.force_authenticate(self.student)
        r = self.api.post(f'/api/deadlines/{self.d1.pk}/comments/', {'text': '   '})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Comment.objects.exists())

    def test_other_group_cannot_comment(self):
        self.api.force_authenticate(self.other)
        r = self.api.post(f'/api/deadlines/{self.d1.pk}/comments/', {'text': 'Привет'})
        self.assertEqual(r.status_code, 404)

    def test_headman_answers_in_cabinet(self):
        self.client.force_login(self.headman)
        self.client.post(reverse('planner:comment_add', args=[self.d1.pk]), {'text': 'Да, в PDF'})
        self.assertTrue(Comment.objects.filter(deadline=self.d1, author=self.headman).exists())

    def test_only_author_or_headman_deletes(self):
        c = Comment.objects.create(deadline=self.d1, author=self.headman, text='Сдаём в PDF')
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(reverse('planner:comment_delete', args=[c.pk])).status_code, 403)
        self.client.force_login(self.headman)
        self.client.post(reverse('planner:comment_delete', args=[c.pk]))
        self.assertFalse(Comment.objects.filter(pk=c.pk).exists())


class GroupTests(BaseData):
    def test_student_cannot_manage_group(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(reverse('planner:group_new_code')).status_code, 403)
        self.g1.refresh_from_db()
        self.assertEqual(self.g1.join_code, 'VTIPO242')

    def test_headman_sees_join_code(self):
        self.client.force_login(self.headman)
        self.assertContains(self.client.get(reverse('planner:group')), 'VTIPO242')

    def test_headman_regenerates_code(self):
        self.client.force_login(self.headman)
        self.client.post(reverse('planner:group_new_code'))
        self.g1.refresh_from_db()
        self.assertNotEqual(self.g1.join_code, 'VTIPO242')
        self.assertRegex(self.g1.join_code, r'^[A-Z0-9]{8}$')

    def test_headman_removes_member_but_not_self(self):
        self.client.force_login(self.headman)
        self.client.post(reverse('planner:group_remove_member', args=[self.student.profile.pk]))
        self.student.profile.refresh_from_db()
        self.assertIsNone(self.student.profile.group)
        self.client.post(reverse('planner:group_remove_member', args=[self.headman.profile.pk]))
        self.headman.profile.refresh_from_db()
        self.assertEqual(self.headman.profile.group, self.g1)

    def test_cannot_remove_member_of_other_group(self):
        self.client.force_login(self.headman)
        r = self.client.post(reverse('planner:group_remove_member', args=[self.other.profile.pk]))
        self.assertEqual(r.status_code, 404)


class ProfileTests(BaseData):
    def test_update_name(self):
        self.client.force_login(self.student)
        self.client.post(reverse('accounts:profile'), {'first_name': 'Айдана', 'last_name': 'Новая', 'email': ''})
        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name, 'Айдана')

    def test_change_password(self):
        self.client.force_login(self.student)
        self.client.post(reverse('accounts:password_change'), {
            'old_password': 'pass-Strong-123', 'new_password1': 'Novyi-Parol-2026', 'new_password2': 'Novyi-Parol-2026'})
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password('Novyi-Parol-2026'))


class CalendarTests(BaseData):
    def test_month_shows_deadline(self):
        self.client.force_login(self.headman)
        m = timezone.localtime(self.d1.due_at)
        r = self.client.get(reverse('planner:calendar') + f'?m={m.year}-{m.month}')
        self.assertContains(r, 'Лаба 10')
        self.assertNotContains(r, '>Тест<')  # дедлайн другой группы

    def test_bad_month_param_does_not_crash(self):
        self.client.force_login(self.headman)
        self.assertEqual(self.client.get(reverse('planner:calendar') + '?m=abc').status_code, 200)

    def test_ics_export(self):
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:calendar_ics'))
        body = r.content.decode()
        self.assertEqual(r['Content-Type'], 'text/calendar; charset=utf-8')
        self.assertIn('BEGIN:VCALENDAR', body)
        self.assertIn('SUMMARY:Лаба 10 (Сети)', body)
        self.assertNotIn('Тест', body)

    def test_feed_by_token_without_login(self):
        url = reverse('planner:calendar_feed', args=[self.student.profile.feed_token])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn('Лаба 10', r.content.decode())

    def test_feed_reset_invalidates_old_link(self):
        old = self.headman.profile.feed_token
        self.client.force_login(self.headman)
        self.client.post(reverse('planner:calendar_feed_reset'))
        self.client.logout()
        self.assertEqual(self.client.get(reverse('planner:calendar_feed', args=[old])).status_code, 404)


class StatsTests(BaseData):
    def test_student_has_no_access(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('planner:stats')).status_code, 403)

    def test_headman_sees_percent_and_late(self):
        Completion.objects.create(deadline=self.d1, student=self.student,
                                  done_at=self.d1.due_at + timedelta(hours=2))
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:stats'))
        self.assertContains(r, '50%')
        self.assertContains(r, 'Лаба 10')
        self.assertNotContains(r, 'Матанализ')


class ApiFeatureTests(BaseData):
    def setUp(self):
        self.api = APIClient()

    def test_comments_via_api(self):
        self.api.force_authenticate(self.student)
        r = self.api.post(f'/api/deadlines/{self.d1.pk}/comments/', {'text': 'Вопрос'})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(self.api.get(f'/api/deadlines/{self.d1.pk}/comments/').json()), 1)

    def test_notifications_via_api(self):
        Notification.objects.create(user=self.student, text='Новое')
        Notification.objects.create(user=self.headman, text='Чужое')
        self.api.force_authenticate(self.student)
        data = self.api.get('/api/notifications/?unread=1').json()
        self.assertEqual([n['text'] for n in data['results']], ['Новое'])
        self.assertEqual(self.api.post('/api/notifications/read-all/').json()['marked'], 1)

    def test_api_create_sends_notifications(self):
        self.api.force_authenticate(self.headman)
        self.api.post('/api/deadlines/', {'subject': self.net.pk, 'title': 'Из API',
                                          'due_at': (timezone.now() + timedelta(days=1)).isoformat()})
        self.assertTrue(Notification.objects.filter(user=self.student, text__contains='Из API').exists())


class ChartDataTests(BaseData):
    """Данные для кольца, тепловой карты и столбиков."""

    def test_semester_bounds(self):
        from datetime import date
        from planner.services import semester_bounds
        self.assertEqual(semester_bounds(date(2026, 12, 13)), (date(2026, 9, 1), 'осенний семестр'))
        self.assertEqual(semester_bounds(date(2027, 1, 10)), (date(2026, 9, 1), 'осенний семестр'))
        self.assertEqual(semester_bounds(date(2027, 3, 2)), (date(2027, 2, 1), 'весенний семестр'))

    def test_daily_completions_split_on_time_and_late(self):
        from planner.services import daily_completions, rhythm
        late = Completion.objects.create(deadline=self.d1, student=self.student,
                                         done_at=self.d1.due_at + timedelta(hours=3))
        today = timezone.localdate(late.done_at)
        days = daily_completions(Completion.objects.all(), today - timedelta(days=2), today)
        self.assertEqual(len(days), 3)
        self.assertEqual(days[-1], {'date': today.isoformat(), 'count': 1, 'ontime': 0, 'late': 1})
        self.assertEqual(rhythm(days)['ontime_pct'], 0)
        self.assertEqual(rhythm(days)['active'], 1)

    def test_dashboard_and_stats_get_chart_data(self):
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:dashboard'))
        self.assertContains(r, 'id="heat-data"')
        self.assertContains(r, 'data-radial')
        r = self.client.get(reverse('planner:stats'))
        self.assertContains(r, 'id="bars-data"')
        self.assertIn('ontime', r.context['totals'])


class CabinetTests(BaseData):
    """Кабинет старосты и преподавателя и страница описания API."""

    def test_api_docs_open_without_login(self):
        r = self.client.get(reverse('api-docs'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '/api/token/')

    def test_headman_dashboard_shows_group_numbers(self):
        Completion.objects.create(deadline=self.d1, student=self.student)
        self.client.force_login(self.headman)
        r = self.client.get(reverse('planner:dashboard'))
        self.assertContains(r, 'Сдачи группы за неделю')
        self.assertNotContains(r, 'Мои задачи')
        self.assertGreaterEqual(r.context['students'], 2)

    def test_student_sees_app_screen(self):
        self.client.force_login(self.student)
        r = self.client.get(reverse('planner:dashboard'))
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, 'Это кабинет преподавателя и старосты', status_code=403)
        self.assertNotContains(r, 'Статистика', status_code=403)

    def test_student_can_still_download_file_link(self):
        # Ссылки на файлы приходят в приложение из API, поэтому скачивание остаётся доступным
        from django.core.files.base import ContentFile
        att = Attachment(deadline=self.d1, original_name='a.pdf', size=10, uploaded_by=self.headman)
        with override_settings(MEDIA_ROOT=TMP_MEDIA):
            att.file.save('a.pdf', ContentFile(PDF))
            self.client.force_login(self.student)
            self.assertEqual(self.client.get(reverse('planner:attachment_download', args=[att.pk])).status_code, 200)
