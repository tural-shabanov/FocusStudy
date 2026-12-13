from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

HEX_COLOR = RegexValidator(r'^#[0-9A-Fa-f]{6}$', 'Цвет в формате #RRGGBB, например #2FA8E8.')
JOIN_CODE = RegexValidator(r'^[A-Z0-9]{4,12}$', 'Только заглавные латинские буквы и цифры, от 4 до 12 символов.')


class Priority(models.TextChoices):
    LOW = 'low', 'Низкий'
    MID = 'mid', 'Средний'
    HIGH = 'high', 'Высокий'


class StudyGroup(models.Model):
    """Учебная группа, например ВТиПО-24-2."""

    name = models.CharField('название', max_length=50, unique=True)
    join_code = models.CharField('код для вступления', max_length=12, unique=True, validators=[JOIN_CODE])
    created_at = models.DateTimeField('создана', auto_now_add=True)

    class Meta:
        verbose_name = 'учебная группа'
        verbose_name_plural = 'учебные группы'
        ordering = ['name']

    def __str__(self):
        return self.name


class Subject(models.Model):
    """Предмет группы со своим цветом, как в макетах FocusStudy."""

    group = models.ForeignKey(StudyGroup, on_delete=models.CASCADE, related_name='subjects', verbose_name='группа')
    name = models.CharField('название', max_length=100)
    color = models.CharField('цвет', max_length=7, default='#2FA8E8', validators=[HEX_COLOR])
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='subjects', verbose_name='преподаватель')

    class Meta:
        verbose_name = 'предмет'
        verbose_name_plural = 'предметы'
        ordering = ['name']
        constraints = [models.UniqueConstraint(fields=['group', 'name'], name='unique_subject_in_group')]

    def __str__(self):
        return self.name


class Deadline(models.Model):
    """Срок сдачи, опубликованный для всей группы старостой или преподавателем."""

    class Kind(models.TextChoices):
        LAB = 'lab', 'Лабораторная'
        TEST = 'test', 'Тест'
        ESSAY = 'essay', 'Эссе'
        PROJECT = 'project', 'Проект'
        OTHER = 'other', 'Другое'

    group = models.ForeignKey(StudyGroup, on_delete=models.CASCADE, related_name='deadlines', verbose_name='группа')
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name='deadlines', verbose_name='предмет')
    title = models.CharField('название', max_length=150)
    kind = models.CharField('тип', max_length=10, choices=Kind.choices, default=Kind.LAB)
    description = models.TextField('описание', blank=True)
    due_at = models.DateTimeField('срок сдачи')
    priority = models.CharField('приоритет', max_length=4, choices=Priority.choices, default=Priority.MID)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   related_name='published_deadlines', verbose_name='опубликовал')
    created_at = models.DateTimeField('создан', auto_now_add=True)
    updated_at = models.DateTimeField('изменён', auto_now=True)

    class Meta:
        verbose_name = 'дедлайн группы'
        verbose_name_plural = 'дедлайны группы'
        ordering = ['due_at']
        indexes = [models.Index(fields=['group', 'due_at'])]

    def __str__(self):
        return self.title

    def clean(self):
        # Предмет должен принадлежать той же группе, что и дедлайн
        if self.subject_id and self.group_id and self.subject.group_id != self.group_id:
            raise ValidationError({'subject': 'Предмет относится к другой группе.'})

    @property
    def is_overdue(self):
        return self.due_at < timezone.now()


class Completion(models.Model):
    """Отметка студента, что он сдал дедлайн группы."""

    deadline = models.ForeignKey(Deadline, on_delete=models.CASCADE, related_name='completions', verbose_name='дедлайн')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='completions',
                                verbose_name='студент')
    done_at = models.DateTimeField('сдано', default=timezone.now)

    class Meta:
        verbose_name = 'отметка о сдаче'
        verbose_name_plural = 'отметки о сдаче'
        constraints = [models.UniqueConstraint(fields=['deadline', 'student'], name='one_completion_per_student')]

    def __str__(self):
        return f'{self.student} сдал «{self.deadline.title}»'

    @property
    def on_time(self):
        return self.done_at <= self.deadline.due_at


class PersonalTask(models.Model):
    """Личная задача студента, видна только ему."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='tasks',
                              verbose_name='владелец')
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, blank=True, related_name='tasks',
                                verbose_name='предмет')
    title = models.CharField('название', max_length=150)
    notes = models.TextField('заметки', blank=True)
    due_at = models.DateTimeField('срок', null=True, blank=True)
    priority = models.CharField('приоритет', max_length=4, choices=Priority.choices, default=Priority.MID)
    is_done = models.BooleanField('выполнено', default=False)
    created_at = models.DateTimeField('создана', auto_now_add=True)

    class Meta:
        verbose_name = 'личная задача'
        verbose_name_plural = 'личные задачи'
        ordering = ['is_done', 'due_at']

    def __str__(self):
        return self.title


def attachment_path(instance, filename):
    # Имя файла на диске случайное: исходное имя хранится отдельно и не попадает в путь
    import uuid
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'bin'
    return f'attachments/{instance.deadline_id}/{uuid.uuid4().hex}.{ext}'


class Attachment(models.Model):
    """Файл к дедлайну: методичка, задание, шаблон отчёта."""

    deadline = models.ForeignKey(Deadline, on_delete=models.CASCADE, related_name='attachments', verbose_name='дедлайн')
    file = models.FileField('файл', upload_to=attachment_path)
    original_name = models.CharField('имя файла', max_length=200)
    size = models.PositiveIntegerField('размер, байт')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    related_name='attachments', verbose_name='загрузил')
    created_at = models.DateTimeField('загружен', auto_now_add=True)

    class Meta:
        verbose_name = 'файл'
        verbose_name_plural = 'файлы'
        ordering = ['created_at']

    def __str__(self):
        return self.original_name

    def delete(self, *args, **kwargs):
        storage, name = self.file.storage, self.file.name
        super().delete(*args, **kwargs)
        if name:
            storage.delete(name)


class Comment(models.Model):
    """Вопрос или комментарий под дедлайном."""

    deadline = models.ForeignKey(Deadline, on_delete=models.CASCADE, related_name='comments', verbose_name='дедлайн')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='comments',
                               verbose_name='автор')
    text = models.TextField('текст', max_length=1000)
    created_at = models.DateTimeField('написан', auto_now_add=True)

    class Meta:
        verbose_name = 'комментарий'
        verbose_name_plural = 'комментарии'
        ordering = ['created_at']

    def __str__(self):
        return self.text[:50]


class Notification(models.Model):
    """Уведомление внутри приложения: новый дедлайн, изменение срока, новый вопрос."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications',
                             verbose_name='кому')
    text = models.CharField('текст', max_length=255)
    link = models.CharField('ссылка', max_length=200, blank=True)
    is_read = models.BooleanField('прочитано', default=False)
    created_at = models.DateTimeField('создано', auto_now_add=True)

    class Meta:
        verbose_name = 'уведомление'
        verbose_name_plural = 'уведомления'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'is_read'])]

    def __str__(self):
        return self.text
