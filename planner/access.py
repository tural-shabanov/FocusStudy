"""Правила доступа: кто какие данные видит и кто что может менять.

Используются и в страницах (views), и в REST API, чтобы правила были в одном месте.
"""
from django.db.models import Q

from accounts.models import Profile

from .models import Deadline, PersonalTask, Subject


def role(user):
    return user.profile.role if user.is_authenticated else None


def visible_deadlines(user):
    """Студент и староста видят дедлайны своей группы, преподаватель: по своим предметам."""
    qs = Deadline.objects.select_related('subject', 'group', 'created_by')
    if user.is_superuser:
        return qs
    if role(user) == Profile.Role.TEACHER:
        return qs.filter(subject__teacher=user)
    group = user.profile.group
    return qs.filter(group=group) if group else qs.none()


def publishable_subjects(user):
    """Предметы, по которым пользователь может публиковать дедлайны."""
    if user.is_superuser:
        return Subject.objects.all()
    if role(user) == Profile.Role.HEADMAN and user.profile.group:
        return Subject.objects.filter(group=user.profile.group)
    if role(user) == Profile.Role.TEACHER:
        return Subject.objects.filter(teacher=user)
    return Subject.objects.none()


def can_edit_deadline(user, deadline):
    if user.is_superuser:
        return True
    if role(user) == Profile.Role.HEADMAN:
        return deadline.group_id == user.profile.group_id
    if role(user) == Profile.Role.TEACHER:
        return deadline.subject.teacher_id == user.id
    return False


def can_mark_done(user, deadline):
    """Отмечать сдачу могут студенты и староста этой группы."""
    return (role(user) in (Profile.Role.STUDENT, Profile.Role.HEADMAN)
            and deadline.group_id == user.profile.group_id)


def can_manage_subjects(user):
    return user.is_superuser or (role(user) == Profile.Role.HEADMAN and user.profile.group_id is not None)


def own_tasks(user):
    return PersonalTask.objects.filter(owner=user).select_related('subject')


def group_subjects(user):
    """Предметы, которые пользователь может выбрать в своей личной задаче."""
    if role(user) == Profile.Role.TEACHER:
        return Subject.objects.filter(teacher=user)
    group = user.profile.group
    return Subject.objects.filter(group=group) if group else Subject.objects.none()


def search(qs, text):
    if text:
        qs = qs.filter(Q(title__icontains=text) | Q(subject__name__icontains=text))
    return qs
