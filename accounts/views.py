from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.messages.views import SuccessMessageMixin
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from planner.forms import ProfileForm

from .forms import SignUpForm


def signup(request):
    if request.user.is_authenticated:
        return redirect('planner:dashboard')
    form = SignUpForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f'Добро пожаловать в группу {user.profile.group}!')
        return redirect('planner:dashboard')
    return render(request, 'accounts/signup.html', {'form': form})


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Профиль сохранён.')
        return redirect('accounts:profile')
    return render(request, 'accounts/profile.html', {'form': form})


class PasswordChange(SuccessMessageMixin, auth_views.PasswordChangeView):
    template_name = 'planner/form.html'
    success_url = reverse_lazy('accounts:profile')
    success_message = 'Пароль изменён.'
    extra_context = {'title': 'Смена пароля'}
