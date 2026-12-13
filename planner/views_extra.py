"""Файлы и вопросы к дедлайну, уведомления, группа, календарь, экспорт .ics, статистика."""
import calendar as pycal
import secrets
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Profile

from . import access, services
from .decorators import cabinet_required
from .forms import AttachmentForm, CommentForm, SubjectForm
from .models import Attachment, Comment, Completion, Deadline, Notification, StudyGroup

# ---------- файлы к дедлайну ----------


@cabinet_required
@require_POST
def attachment_upload(request, pk):
    deadline = get_object_or_404(access.visible_deadlines(request.user), pk=pk)
    if not access.can_edit_deadline(request.user, deadline):
        raise PermissionDenied('Прикреплять файлы может только староста группы или преподаватель предмета.')
    form = AttachmentForm(request.POST, request.FILES)
    if form.is_valid():
        f = form.cleaned_data['file']
        Attachment.objects.create(deadline=deadline, file=f, original_name=f.name[:200], size=f.size,
                                  uploaded_by=request.user)
        messages.success(request, f'Файл «{f.name}» прикреплён.')
    else:
        messages.error(request, ' '.join(form.errors.get('file', ['Не удалось загрузить файл.'])))
    return redirect('planner:deadline_detail', pk=pk)


@login_required
def attachment_download(request, pk):
    """Файл отдаётся только тем, кто видит дедлайн; прямой ссылки на папку media нет."""
    att = get_object_or_404(Attachment.objects.select_related('deadline'), pk=pk)
    if not access.visible_deadlines(request.user).filter(pk=att.deadline_id).exists():
        raise Http404('Файл не найден.')
    return FileResponse(att.file.open('rb'), as_attachment=True, filename=att.original_name)


@cabinet_required
@require_POST
def attachment_delete(request, pk):
    att = get_object_or_404(Attachment.objects.select_related('deadline__subject'), pk=pk)
    if not access.visible_deadlines(request.user).filter(pk=att.deadline_id).exists():
        raise Http404('Файл не найден.')
    if not access.can_edit_deadline(request.user, att.deadline):
        raise PermissionDenied('Удалять файлы может только староста группы или преподаватель предмета.')
    deadline_id = att.deadline_id
    att.delete()
    messages.success(request, 'Файл удалён.')
    return redirect('planner:deadline_detail', pk=deadline_id)


# ---------- вопросы к дедлайну ----------


@cabinet_required
@require_POST
def comment_add(request, pk):
    deadline = get_object_or_404(access.visible_deadlines(request.user), pk=pk)
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.deadline, comment.author = deadline, request.user
        comment.save()
        services.on_comment(comment)
    else:
        messages.error(request, ' '.join(form.errors.get('text', ['Не удалось отправить вопрос.'])))
    return redirect(f'/deadlines/{pk}/#comments')


@cabinet_required
@require_POST
def comment_delete(request, pk):
    comment = get_object_or_404(Comment.objects.select_related('deadline__subject'), pk=pk)
    if not access.visible_deadlines(request.user).filter(pk=comment.deadline_id).exists():
        raise Http404('Комментарий не найден.')
    if comment.author != request.user and not access.can_edit_deadline(request.user, comment.deadline):
        raise PermissionDenied('Удалить можно только свой комментарий.')
    deadline_id = comment.deadline_id
    comment.delete()
    return redirect(f'/deadlines/{deadline_id}/#comments')


# ---------- уведомления ----------


@cabinet_required
def notification_list(request):
    items = request.user.notifications.all()[:50]
    return render(request, 'planner/notifications.html', {'items': items})


@cabinet_required
def notification_open(request, pk):
    n = get_object_or_404(Notification, pk=pk, user=request.user)
    n.is_read = True
    n.save(update_fields=['is_read'])
    # Ведём только по внутренним ссылкам приложения
    return redirect(n.link if n.link.startswith('/') and not n.link.startswith('//') else 'planner:notification_list')


@cabinet_required
@require_POST
def notification_read_all(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect('planner:notification_list')


# ---------- группа ----------


@cabinet_required
def group_page(request):
    group = request.user.profile.group
    if group is None:
        return render(request, 'planner/group.html', {'group': None})
    members = Profile.objects.filter(group=group).select_related('user').order_by('-role', 'user__last_name')
    return render(request, 'planner/group.html', {
        'group': group,
        'members': members,
        'subjects': access.group_subjects(request.user).annotate(n=Count('deadlines')),
        'can_manage': access.can_manage_subjects(request.user),
    })


def _require_headman(request):
    if not access.can_manage_subjects(request.user):
        raise PermissionDenied('Управлять группой может только староста.')
    return request.user.profile.group


@cabinet_required
@require_POST
def group_new_code(request):
    group = _require_headman(request)
    while True:
        code = secrets.token_hex(4).upper()  # 8 символов: 0-9 и A-F
        if not StudyGroup.objects.filter(join_code=code).exists():
            break
    group.join_code = code
    group.save(update_fields=['join_code'])
    messages.success(request, f'Новый код группы: {code}. Старый код больше не работает.')
    return redirect('planner:group')


@cabinet_required
@require_POST
def group_remove_member(request, pk):
    group = _require_headman(request)
    profile = get_object_or_404(Profile, pk=pk, group=group)
    if profile.user == request.user:
        messages.error(request, 'Нельзя исключить из группы самого себя.')
        return redirect('planner:group')
    profile.group = None
    profile.save(update_fields=['group'])
    messages.success(request, f'{profile.user.get_full_name() or profile.user.username} исключён из группы.')
    return redirect('planner:group')


@cabinet_required
def subject_create(request):
    group = _require_headman(request)
    form = SubjectForm(request.POST or None, group=group)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Предмет добавлен.')
        return redirect('planner:group')
    return render(request, 'planner/form.html', {'form': form, 'title': 'Новый предмет'})


# ---------- календарь месяца ----------

MONTHS = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь',
          'Ноябрь', 'Декабрь']


@cabinet_required
def calendar_month(request):
    today = timezone.localdate()
    try:
        y, m = map(int, request.GET.get('m', f'{today.year}-{today.month}').split('-'))
        first = date(y, m, 1)
    except (ValueError, TypeError):
        first = today.replace(day=1)
    weeks = pycal.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month)
    start, end = weeks[0][0], weeks[-1][-1]
    deadlines = access.visible_deadlines(request.user).filter(
        due_at__date__gte=start - timedelta(days=1), due_at__date__lte=end + timedelta(days=1))
    done_ids = set(Completion.objects.filter(student=request.user).values_list('deadline_id', flat=True))
    by_day = {}
    for d in deadlines:
        by_day.setdefault(timezone.localdate(d.due_at), []).append(d)
    grid = [[{'date': day, 'other': day.month != first.month, 'today': day == today,
              'items': by_day.get(day, [])} for day in week] for week in weeks]
    prev_m = (first - timedelta(days=1)).replace(day=1)
    next_m = (first + timedelta(days=32)).replace(day=1)
    return render(request, 'planner/calendar.html', {
        'grid': grid, 'title': f'{MONTHS[first.month - 1]} {first.year}', 'done_ids': done_ids,
        'prev': f'{prev_m.year}-{prev_m.month}', 'next': f'{next_m.year}-{next_m.month}',
        'feed_url': request.build_absolute_uri(f'/calendar/feed/{request.user.profile.feed_token}.ics'),
    })


# ---------- экспорт в календарь телефона ----------


def _ics_response(user, filename):
    deadlines = access.visible_deadlines(user).filter(due_at__gte=timezone.now() - timedelta(days=30))
    group = user.profile.group
    body = services.build_ics(deadlines, f'FocusStudy · {group}' if group else 'FocusStudy')
    resp = HttpResponse(body, content_type='text/calendar; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp


@cabinet_required
def calendar_ics(request):
    return _ics_response(request.user, 'focusstudy.ics')


def calendar_feed(request, token):
    """Подписка для Google/Apple Календаря: вход по секретному ключу из ссылки, без пароля."""
    profile = Profile.objects.filter(feed_token=token).select_related('user').first()
    if profile is None or not profile.user.is_active:
        raise Http404('Календарь не найден.')
    return _ics_response(profile.user, 'focusstudy.ics')


@cabinet_required
@require_POST
def calendar_feed_reset(request):
    import uuid
    profile = request.user.profile
    profile.feed_token = uuid.uuid4()
    profile.save(update_fields=['feed_token'])
    messages.success(request, 'Ссылка на календарь обновлена. Старая больше не работает.')
    return redirect('planner:calendar')


# ---------- статистика ----------


@cabinet_required
def stats(request):
    if not request.user.profile.can_publish and not request.user.is_superuser:
        raise PermissionDenied('Статистика доступна старосте и преподавателю.')
    now = timezone.now()
    deadlines = access.visible_deadlines(request.user).annotate(
        done=Count('completions', distinct=True)).order_by('-due_at')[:30]
    rows = []
    for d in deadlines:
        members = Profile.objects.filter(group=d.group).exclude(role=Profile.Role.TEACHER).count()
        late = sum(1 for c in d.completions.all() if not c.on_time)
        rows.append({'d': d, 'members': members, 'done': d.done, 'late': late,
                     'pct': round(d.done / members * 100) if members else 0})

    # По студентам: только для группы старосты или групп предметов преподавателя
    group_ids = set(access.visible_deadlines(request.user).values_list('group_id', flat=True))
    students = Profile.objects.filter(group_id__in=group_ids).exclude(role=Profile.Role.TEACHER).select_related('user')
    visible = access.visible_deadlines(request.user)
    people = []
    for p in students:
        comps = Completion.objects.filter(student=p.user, deadline__in=visible).select_related('deadline')
        done = comps.count()
        late = sum(1 for c in comps if not c.on_time)
        missed = visible.filter(group=p.group, due_at__lt=now).exclude(completions__student=p.user).count()
        people.append({'p': p, 'done': done, 'late': late, 'missed': missed})
    people.sort(key=lambda r: (-(r['missed'] + r['late']), r['p'].user.last_name))
    # Столбики сдач по дням за семестр
    today = timezone.localdate(now)
    start, period = services.semester_bounds(today)
    days = services.daily_completions(Completion.objects.filter(deadline__in=visible), start, today)
    bars = {'days': [{'date': d['date'], 'ontime': d['ontime'], 'late': d['late']} for d in days]}
    totals = {'ontime': sum(d['ontime'] for d in days), 'late': sum(d['late'] for d in days)}
    return render(request, 'planner/stats.html', {'rows': rows, 'people': people, 'bars': bars,
                                                  'totals': totals, 'period': period})
