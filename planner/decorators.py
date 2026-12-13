"""Доступ к веб-кабинету: только староста, преподаватель и администратор.

Студенты работают через мобильное приложение (REST API). На сайте они видят экран-подсказку.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import render


def is_cabinet_user(user):
    return user.is_superuser or user.profile.can_publish


def cabinet_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_cabinet_user(request.user):
            return render(request, 'planner/students.html', status=403)
        return view(request, *args, **kwargs)
    return login_required(wrapper)
