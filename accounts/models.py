import uuid

from django.conf import settings
from django.db import models


class Profile(models.Model):
    """Профиль пользователя: роль и учебная группа."""

    class Role(models.TextChoices):
        STUDENT = 'student', 'Студент'
        HEADMAN = 'headman', 'Староста'
        TEACHER = 'teacher', 'Преподаватель'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile',
                                verbose_name='пользователь')
    role = models.CharField('роль', max_length=10, choices=Role.choices, default=Role.STUDENT)
    group = models.ForeignKey('planner.StudyGroup', on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='members', verbose_name='группа')
    # Секретный ключ ссылки на календарь (.ics): по нему календарь телефона забирает сроки без входа
    feed_token = models.UUIDField('ключ календаря', default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        verbose_name = 'профиль'
        verbose_name_plural = 'профили'

    def __str__(self):
        return f'{self.user.get_full_name() or self.user.username} ({self.get_role_display()})'

    @property
    def can_publish(self):
        """Публиковать дедлайны группы может староста или преподаватель."""
        return self.role in (self.Role.HEADMAN, self.Role.TEACHER)
