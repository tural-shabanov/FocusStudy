from django import forms
from django.utils import timezone

from django.contrib.auth.models import User

from . import access, services
from .models import Comment, Deadline, PersonalTask, Subject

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


class PersonalTaskForm(forms.ModelForm):
    class Meta:
        model = PersonalTask
        fields = ('title', 'subject', 'due_at', 'priority', 'notes')
        widgets = {'due_at': DT_WIDGET, 'notes': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subject'].queryset = access.group_subjects(user)
        self.fields['subject'].required = False
        self.fields['due_at'].input_formats = ['%Y-%m-%dT%H:%M']

    def clean_title(self):
        title = self.cleaned_data['title'].strip()
        if not title:
            raise forms.ValidationError('Введите название задачи.')
        return title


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
        exists = Subject.objects.filter(group=self.group, name__iexact=name).exclude(pk=self.instance.pk)
        if exists.exists():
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
