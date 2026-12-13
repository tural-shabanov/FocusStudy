from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Profile

from . import access, services
from .forms import AttachmentForm, CommentForm, DeadlineForm, PersonalTaskForm
from .models import Completion, Deadline, Subject


def bucket(due, now):
    """Группа срочности для списка: как в макете FocusStudy."""
    if due is None:
        return 'Без срока'
    if due < now:
        return 'Просрочено'
    if timezone.localdate(due) == timezone.localdate(now):
        return 'Сегодня'
    if due < now + timedelta(days=7):
        return 'На неделе'
    return 'Позже'


@login_required
def dashboard(request):
    user, now = request.user, timezone.now()
    is_student = access.role(user) in (Profile.Role.STUDENT, Profile.Role.HEADMAN)
    deadlines = list(access.visible_deadlines(user).filter(due_at__gte=now - timedelta(days=14)))
    done_ids = set(Completion.objects.filter(student=user).values_list('deadline_id', flat=True))
    week = [d for d in deadlines if now <= d.due_at < now + timedelta(days=7)]
    week_done = [d for d in week if d.id in done_ids]
    overdue = [d for d in deadlines if is_student and d.due_at < now and d.id not in done_ids]
    active_tasks = access.own_tasks(user).filter(is_done=False).count()

    # Лента из 7 дней с цветными точками сдач, как на главной в макете
    today = timezone.localdate(now)
    names = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
    strip = []
    for i in range(7):
        day = today + timedelta(days=i)
        colors = [d.subject.color for d in deadlines if timezone.localdate(d.due_at) == day][:3]
        strip.append({'wd': names[day.weekday()], 'dn': day.day, 'today': i == 0, 'dots': colors})

    order = ['Просрочено', 'Сегодня', 'На неделе', 'Позже', 'Без срока']
    groups = {k: [] for k in order}
    for d in deadlines:
        if is_student and d.id in done_ids:
            continue
        if not is_student and d.due_at < now:
            continue
        groups[bucket(d.due_at, now)].append({'kind': 'group', 'obj': d})
    for t in access.own_tasks(user).filter(is_done=False):
        groups[bucket(t.due_at, now)].append({'kind': 'task', 'obj': t})
    for items in groups.values():
        items.sort(key=lambda i: (i['obj'].due_at is None, i['obj'].due_at or now))

    context = {
        'week_total': len(week),
        'week_done': len(week_done),
        'progress': round(len(week_done) / len(week) * 100) if week else 0,
        'overdue': len(overdue),
        'active_tasks': active_tasks,
        'segments': [i < len(week_done) for i in range(len(week))] or [False] * 4,
        'strip': strip,
        'groups': [(k, v) for k, v in groups.items() if v],
        'is_student': is_student,
        'now': now,
    }
    start, period = services.semester_bounds(today)
    visible = access.visible_deadlines(user)
    if user.profile.can_publish:
        # Кабинет старосты и преподавателя: цифры по группе, а не по себе
        members = dict(Profile.objects.exclude(role=Profile.Role.TEACHER).filter(group__isnull=False)
                       .values('group').annotate(n=Count('id')).values_list('group', 'n'))
        expected = sum(members.get(d.group_id, 0) for d in week)
        got = Completion.objects.filter(deadline__in=[d.id for d in week]).count()
        past = list(visible.filter(due_at__lt=now, due_at__gte=timezone.make_aware(
            datetime.combine(start, time.min))))
        past_expected = sum(members.get(d.group_id, 0) for d in past)
        group_ids = set(visible.values_list('group_id', flat=True))
        context.update({
            'cabinet': True,
            'week_got': got, 'week_expected': expected,
            'progress': round(got / expected * 100) if expected else 0,
            'students': sum(members.get(g, 0) for g in group_ids),
            'groups_count': len(group_ids),
            'missed': max(0, past_expected - Completion.objects.filter(deadline__in=past).count()),
        })
        comps = Completion.objects.filter(deadline__in=visible)
    else:
        comps = Completion.objects.filter(student=user)
    # Тепловая карта сдач за семестр: у студента свои, в кабинете сдачи всей группы
    days = services.daily_completions(comps, start, today)
    context['heat'] = {'days': [{'date': d['date'], 'count': d['count']} for d in days], 'period': period}
    context['rhythm'] = services.rhythm(days)
    return render(request, 'planner/dashboard.html', context)


# ---------- дедлайны группы ----------

@login_required
def deadline_list(request):
    qs = access.search(access.visible_deadlines(request.user), request.GET.get('q', '').strip())
    subject_id = request.GET.get('subject')
    if subject_id:
        qs = qs.filter(subject_id=subject_id)
    done_ids = set(Completion.objects.filter(student=request.user).values_list('deadline_id', flat=True))
    return render(request, 'planner/deadline_list.html', {
        'deadlines': qs,
        'done_ids': done_ids,
        'subjects': access.group_subjects(request.user),
        'q': request.GET.get('q', ''),
        'subject_id': subject_id or '',
        'can_publish': request.user.profile.can_publish,
    })


@login_required
def deadline_detail(request, pk):
    deadline = get_object_or_404(access.visible_deadlines(request.user), pk=pk)
    can_edit = access.can_edit_deadline(request.user, deadline)
    context = {
        'd': deadline,
        'can_edit': can_edit,
        'can_mark': access.can_mark_done(request.user, deadline),
        'is_done': deadline.completions.filter(student=request.user).exists(),
        'attachments': deadline.attachments.all(),
        'comments': deadline.comments.select_related('author', 'author__profile'),
        'comment_form': CommentForm(),
        'attachment_form': AttachmentForm(),
    }
    if can_edit:
        # Староста и преподаватель видят, кто из группы уже сдал
        members = Profile.objects.filter(group=deadline.group).exclude(role=Profile.Role.TEACHER) \
            .select_related('user').order_by('user__last_name')
        done = {c.student_id: c for c in deadline.completions.all()}
        context['members'] = [{'p': m, 'c': done.get(m.user_id)} for m in members]
        context['done_count'] = len(done)
    return render(request, 'planner/deadline_detail.html', context)


@login_required
def deadline_create(request):
    if not request.user.profile.can_publish:
        raise PermissionDenied('Публиковать дедлайны могут только староста и преподаватель.')
    form = DeadlineForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        d = form.save()
        services.on_deadline_created(d, request.user)
        messages.success(request, f'Дедлайн «{d.title}» опубликован для группы {d.group}.')
        return redirect('planner:deadline_detail', pk=d.pk)
    return render(request, 'planner/form.html', {'form': form, 'title': 'Новый дедлайн группы'})


@login_required
def deadline_update(request, pk):
    deadline = get_object_or_404(access.visible_deadlines(request.user), pk=pk)
    if not access.can_edit_deadline(request.user, deadline):
        raise PermissionDenied('Изменять дедлайн может только староста группы или преподаватель предмета.')
    old_due, old_title = deadline.due_at, deadline.title
    form = DeadlineForm(request.POST or None, instance=deadline, user=request.user)
    if request.method == 'POST' and form.is_valid():
        d = form.save()
        services.on_deadline_changed(d, old_due, old_title, request.user)
        messages.success(request, 'Изменения сохранены.')
        return redirect('planner:deadline_detail', pk=deadline.pk)
    return render(request, 'planner/form.html', {'form': form, 'title': 'Изменить дедлайн'})


@login_required
def deadline_delete(request, pk):
    deadline = get_object_or_404(access.visible_deadlines(request.user), pk=pk)
    if not access.can_edit_deadline(request.user, deadline):
        raise PermissionDenied('Удалять дедлайн может только староста группы или преподаватель предмета.')
    if request.method == 'POST':
        title, group = deadline.title, deadline.group
        for a in deadline.attachments.all():
            a.delete()  # удаляем и сами файлы с диска
        deadline.delete()
        services.on_deadline_deleted(group, title, request.user)
        messages.success(request, f'Дедлайн «{title}» удалён.')
        return redirect('planner:deadline_list')
    return render(request, 'planner/confirm_delete.html', {'obj': deadline, 'kind': 'дедлайн'})


@login_required
@require_POST
def deadline_toggle(request, pk):
    deadline = get_object_or_404(access.visible_deadlines(request.user), pk=pk)
    if not access.can_mark_done(request.user, deadline):
        raise PermissionDenied('Отмечать сдачу могут только студенты этой группы.')
    completion = Completion.objects.filter(deadline=deadline, student=request.user).first()
    if completion:
        completion.delete()
        messages.info(request, f'«{deadline.title}» снова в работе.')
    else:
        c = Completion.objects.create(deadline=deadline, student=request.user)
        messages.success(request, 'Готово! Сдано вовремя.' if c.on_time else 'Отмечено, но с опозданием.')
    return redirect(request.POST.get('next') or 'planner:dashboard')


# ---------- личные задачи ----------

@login_required
def task_list(request):
    tasks = access.search(access.own_tasks(request.user), request.GET.get('q', '').strip())
    return render(request, 'planner/task_list.html', {'tasks': tasks, 'q': request.GET.get('q', '')})


def _own_task(request, pk):
    task = access.own_tasks(request.user).filter(pk=pk).first()
    if task is None:
        raise Http404('Задача не найдена.')
    return task


@login_required
def task_create(request):
    form = PersonalTaskForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        task = form.save(commit=False)
        task.owner = request.user
        task.save()
        messages.success(request, f'Задача «{task.title}» создана.')
        return redirect('planner:task_list')
    return render(request, 'planner/form.html', {'form': form, 'title': 'Новая личная задача'})


@login_required
def task_update(request, pk):
    task = _own_task(request, pk)
    form = PersonalTaskForm(request.POST or None, instance=task, user=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Изменения сохранены.')
        return redirect('planner:task_list')
    return render(request, 'planner/form.html', {'form': form, 'title': 'Изменить задачу'})


@login_required
def task_delete(request, pk):
    task = _own_task(request, pk)
    if request.method == 'POST':
        task.delete()
        messages.success(request, 'Задача удалена.')
        return redirect('planner:task_list')
    return render(request, 'planner/confirm_delete.html', {'obj': task, 'kind': 'задачу'})


@login_required
@require_POST
def task_toggle(request, pk):
    task = _own_task(request, pk)
    task.is_done = not task.is_done
    task.save(update_fields=['is_done'])
    return redirect(request.POST.get('next') or 'planner:task_list')


# ---------- предметы ----------

@login_required
def subject_delete(request, pk):
    if not access.can_manage_subjects(request.user):
        raise PermissionDenied('Удалять предметы может только староста.')
    subject = get_object_or_404(Subject, pk=pk, group=request.user.profile.group)
    if request.method == 'POST':
        try:
            subject.delete()
            messages.success(request, 'Предмет удалён.')
        except ProtectedError:
            messages.error(request, 'Нельзя удалить предмет, по которому есть дедлайны.')
        return redirect('planner:group')
    return render(request, 'planner/confirm_delete.html', {'obj': subject, 'kind': 'предмет'})
