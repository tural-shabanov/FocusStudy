import secrets

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from planner.models import StudyGroup

from .models import Profile

ROLE_CHOICES = [
    (Profile.Role.STUDENT, 'Студент: вступаю в группу по коду'),
    (Profile.Role.HEADMAN, 'Староста: создаю новую группу'),
    (Profile.Role.TEACHER, 'Преподаватель: подключу группы позже'),
]


def new_join_code():
    """Случайный код группы из 8 символов, которого ещё нет в базе."""
    while True:
        code = secrets.token_hex(4).upper()
        if not StudyGroup.objects.filter(join_code=code).exists():
            return code


class SignUpForm(UserCreationForm):
    """Регистрация с выбором роли.

    Студент вступает в группу по коду старосты, староста создаёт новую группу и получает код,
    преподаватель регистрируется без группы и потом подключает группы по их кодам.
    """

    role = forms.ChoiceField(label='Кто вы', choices=ROLE_CHOICES, initial=Profile.Role.STUDENT,
                             widget=forms.RadioSelect)
    first_name = forms.CharField(label='Имя', max_length=150)
    last_name = forms.CharField(label='Фамилия', max_length=150)
    join_code = forms.CharField(label='Код группы', max_length=12, required=False,
                                help_text='Код выдаёт староста, например VTIPO242.')
    group_name = forms.CharField(label='Название группы', max_length=50, required=False,
                                 help_text='Например, ВТиПО-24-2.')

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'first_name', 'last_name')

    def clean(self):
        data = super().clean()
        role = data.get('role')
        self.group = None
        if role == Profile.Role.STUDENT:
            code = (data.get('join_code') or '').strip().upper()
            if not code:
                self.add_error('join_code', 'Введите код группы.')
            else:
                self.group = StudyGroup.objects.filter(join_code=code).first()
                if self.group is None:
                    self.add_error('join_code', 'Группа с таким кодом не найдена.')
        elif role == Profile.Role.HEADMAN:
            name = (data.get('group_name') or '').strip()
            if len(name) < 2:
                self.add_error('group_name', 'Введите название группы.')
            # SQLite не сравнивает кириллицу без учёта регистра, поэтому сравниваем в Python
            elif any(g.casefold() == name.casefold() for g in StudyGroup.objects.values_list('name', flat=True)):
                self.add_error('group_name', 'Группа с таким названием уже есть. Попросите у её старосты код.')
            data['group_name'] = name
        return data

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            role = self.cleaned_data['role']
            if role == Profile.Role.HEADMAN:
                self.group = StudyGroup.objects.create(name=self.cleaned_data['group_name'], join_code=new_join_code())
            user.profile.role = role
            user.profile.group = self.group
            user.profile.save()
        return user
