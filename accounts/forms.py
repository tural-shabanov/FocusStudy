from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from planner.models import StudyGroup


class SignUpForm(UserCreationForm):
    """Регистрация студента: вступление в группу по коду, который даёт староста."""

    first_name = forms.CharField(label='Имя', max_length=150)
    last_name = forms.CharField(label='Фамилия', max_length=150)
    join_code = forms.CharField(label='Код группы', max_length=12,
                                help_text='Код выдаёт староста, например VTIPO242.')

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'first_name', 'last_name')

    def clean_join_code(self):
        code = self.cleaned_data['join_code'].strip().upper()
        try:
            self.group = StudyGroup.objects.get(join_code=code)
        except StudyGroup.DoesNotExist:
            raise forms.ValidationError('Группа с таким кодом не найдена.')
        return code

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            user.profile.group = self.group
            user.profile.save()
        return user
