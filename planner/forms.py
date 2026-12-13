from django import forms
from django.utils import timezone

from django.contrib.auth.models import User

from . import access, services
from .models import Comment, Deadline, StudyGroup, Subject

DT_WIDGET = forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M')


class DeadlineForm(forms.ModelForm):
    class Meta:
        model = Deadline
        fields = ('subject', 'title', 'kind', 'due_at', 'priority', 'description')
        widgets = {'due_at': DT_WIDGET, 'description': forms.Textarea(attrs={'rows': 4})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields['subject'].queryset = access.publishable_subjects(user)
        self.fields['subject'].empty_label = 'Выберите предмет'
        if access.role(user) == 'teacher' or user.is_superuser:
            # У преподавателя один предмет может быть в нескольких группах: показываем и группу
            self.fields['subject'].label_from_instance = lambda s: f'{s.name} · {s.group}'
        self.fields['due_at'].input_formats = ['%Y-%m-%dT%H:%M']

    def clean_title(self):
        title = self.cleaned_data['title'].strip()
        if len(title) < 3:
            raise forms.ValidationError('Название слишком короткое: минимум 3 символа.')
        return title

    def clean_due_at(self):
        due = self.cleaned_data['due_at']
        # Новый дедлайн нельзя поставить в прошлое; у существующего срок можно оставить прежним
        if self.instance.pk is None and due < timezone.now():
            raise forms.ValidationError('Срок сдачи не может быть в прошлом.')
        return due

    def save(self, commit=True):
        deadline = super().save(commit=False)
        deadline.group = deadline.subject.group
        if deadline.pk is None:
            deadline.created_by = self.user
        if commit:
            deadline.full_clean()
            deadline.save()
        return deadline


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ('name', 'color')
        widgets = {'color': forms.TextInput(attrs={'type': 'color'})}

    def __init__(self, *args, group, **kwargs):
        super().__init__(*args, **kwargs)
        self.group = group

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        others = Subject.objects.filter(group=self.group).exclude(pk=self.instance.pk).values_list('name', flat=True)
        if any(n.casefold() == name.casefold() for n in others):
            raise forms.ValidationError('Такой предмет в группе уже есть.')
        return name

    def save(self, commit=True):
        subject = super().save(commit=False)
        subject.group = self.group
        if commit:
            subject.save()
        return subject


class AttachmentForm(forms.Form):
    file = forms.FileField(label='Файл', help_text='PDF, DOCX, PPTX, XLSX, ZIP, PNG, JPG или TXT, до 10 МБ.')

    def clean_file(self):
        f = self.cleaned_data['file']
        services.validate_upload(f)
        return f


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ('text',)
        labels = {'text': ''}
        widgets = {'text': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Задайте вопрос по дедлайну', 'maxlength': 1000})}

    def clean_text(self):
        text = self.cleaned_data['text'].strip()
        if not text:
            raise forms.ValidationError('Напишите текст вопроса.')
        return text


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email')
        labels = {'first_name': 'Имя', 'last_name': 'Фамилия', 'email': 'Почта'}

    def clean_first_name(self):
        name = self.cleaned_data['first_name'].strip()
        if not name:
            raise forms.ValidationError('Укажите имя.')
        return name


class ConnectGroupForm(forms.Form):
    """Преподаватель подключает группу по коду старосты и указывает свой предмет в ней."""

    join_code = forms.CharField(label='Код группы', max_length=12, help_text='Код показан у старосты на странице «Группа».')
    subject = forms.CharField(label='Ваш предмет', max_length=100, help_text='Например, Backend на Django.')
    color = forms.CharField(label='Цвет предмета', initial='#7B6CF6', widget=forms.TextInput(attrs={'type': 'color'}))

    def __init__(self, *args, teacher, **kwargs):
        super().__init__(*args, **kwargs)
        self.teacher = teacher

    def clean_join_code(self):
        code = self.cleaned_data['join_code'].strip().upper()
        self.group = StudyGroup.objects.filter(join_code=code).first()
        if self.group is None:
            raise forms.ValidationError('Группа с таким кодом не найдена.')
        return code

    def clean(self):
        data = super().clean()
        name = (data.get('subject') or '').strip()
        if not hasattr(self, 'group') or not name:
            return data
        # Сравниваем без учёта регистра в Python: SQLite не умеет этого для кириллицы
        self.existing = next((s for s in Subject.objects.filter(group=self.group)
                              if s.name.casefold() == name.casefold()), None)
        if self.existing and self.existing.teacher_id == self.teacher.id:
            raise forms.ValidationError(f'Вы уже ведёте «{self.existing.name}» в группе {self.group}.')
        if self.existing and self.existing.teacher_id:
            raise forms.ValidationError(f'У предмета «{self.existing.name}» в группе {self.group} уже есть преподаватель.')
        data['subject'] = name
        return data

    def save(self):
        """Берём существующий предмет группы без преподавателя или создаём новый."""
        subject = self.existing
        if subject is None:
            subject = Subject(group=self.group, name=self.cleaned_data['subject'], color=self.cleaned_data['color'])
        subject.teacher = self.teacher
        subject.full_clean()
        subject.save()
        return subject
