from datetime import datetime, time, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Profile

from . import access, services
from .decorators import cabinet_required
from .forms import AttachmentForm, CommentForm, DeadlineForm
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


@cabinet_required
def dashboard(request):
    """Главная кабинета: цифры по группе за неделю и за семестр."""
    user, now = request.user, timezone.now()
    today = timezone.localdate(now)
    visible = access.visible_deadlines(user)
    deadlines = list(visible.filter(due_at__gte=now - timedelta(days=14)).annotate(done=Count('completions')))
    week = [d for d in deadlines if now <= d.due_at < now + timedelta(days=7)]

    # Лента из 7 дней с цветными точками сроков, как на главной в макете
    names = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
    strip = []
    for i in range(7):
        day = today + timedelta(days=i)
        colors = [d.subject.color for d in deadlines if timezone.localdate(d.due_at) == day][:3]
        strip.append({'wd': names[day.weekday()], 'dn': day.day, 'today': i == 0, 'dots': colors})

    # Ближайшие сроки группы
    order = ['Сегодня', 'На неделе', 'Позже']
    groups = {k: [] for k in order}
    for d in deadlines:
        if d.due_at >= now:
            groups[bucket(d.due_at, now)].append({'kind': 'group', 'obj': d})

    # Сколько сдач ждали и сколько получили: по числу студентов в группе каждого дедлайна
    start, period = services.semester_bounds(today)
    members = access.students_per_group()
    expected = sum(members.get(d.group_id, 0) for d in week)
    got = Completion.objects.filter(deadline__in=[d.id for d in week]).count()
    past = list(visible.filter(due_at__lt=now, due_at__gte=timezone.make_aware(datetime.combine(start, time.min))))
    past_expected = sum(members.get(d.group_id, 0) for d in past)
    group_ids = set(access.cabinet_groups(user).values_list('id', flat=True))
    for d in deadlines:
        d.members = members.get(d.group_id, 0)

    # Тепловая карта сдач всей группы за семестр
    days = services.daily_completions(Completion.objects.filter(deadline__in=visible), start, today)
    return render(request, 'planner/dashboard.html', {
        'week_total': len(week),
        'week_got': got, 'week_expected': expected,
        'progress': round(got / expected * 100) if expected else 0,
        'students': sum(members.get(g, 0) for g in group_ids),
        'groups_count': len(group_ids),
        'missed': max(0, past_expected - Completion.objects.filter(deadline__in=past).count()),
        'strip': strip,
        'groups': [(k, v) for k, v in groups.items() if v],
        'now': now,
        'heat': {'days': [{'date': d['date'], 'count': d['count']} for d in days], 'period': period},
        'rhythm': services.rhythm(days),
    })


# ---------- дедлайны группы ----------

@cabinet_required
def deadline_list(request):
    qs = access.search(access.visible_deadlines(request.user), request.GET.get('q', '').strip()) \
        .annotate(done=Count('completions'))
    subject_id = request.GET.get('subject', '')
    group_id = request.GET.get('group', '')
    if subject_id.isdigit():
        qs = qs.filter(subject_id=subject_id)
    if group_id.isdigit():
        qs = qs.filter(group_id=group_id)
    members = access.students_per_group()
    now = timezone.now()
    # Сначала ближайшие сроки, потом прошедшие (свежие выше)
    upcoming = sorted((d for d in qs if d.due_at >= now), key=lambda d: d.due_at)
    past = sorted((d for d in qs if d.due_at < now), key=lambda d: d.due_at, reverse=True)
    for d in upcoming + past:
        d.members = members.get(d.group_id, 0)
    teacher = access.role(request.user) == Profile.Role.TEACHER
    return render(request, 'planner/deadline_list.html', {
        'upcoming': upcoming,
        'past': past,
        'subjects': [] if teacher else access.group_subjects(request.user),
        'groups': access.cabinet_groups(request.user).order_by('name') if teacher else [],
        'q': request.GET.get('q', ''),
        'subject_id': subject_id,
        'group_id': group_id,
        'can_publish': request.user.profile.can_publish,
    })


@cabinet_required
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


@cabinet_required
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


@cabinet_required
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


@cabinet_required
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


@cabinet_required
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


# ---------- предметы ----------

@cabinet_required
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
