"""Группы в кабинете: страница старосты, «Мои группы» преподавателя, карточка студента, ведомость в Excel."""
from io import BytesIO

from django.contrib import messages
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from accounts.models import Profile

from . import access, services
from .decorators import cabinet_required
from .forms import ConnectGroupForm
from .models import Completion, StudyGroup, Subject


def _is_teacher(user):
    return access.role(user) == Profile.Role.TEACHER and not user.is_superuser


def _members_with_progress(group, deadlines, now):
    """Участники группы и их сдачи по переданным дедлайнам."""
    rows = []
    for p in access.group_students(group):
        rows.append({'p': p, **services.student_progress(p.user, deadlines, now)})
    return rows


@cabinet_required
def group_home(request):
    """«Группа» у старосты и «Мои группы» у преподавателя."""
    user, now = request.user, timezone.now()
    if _is_teacher(user):
        groups = []
        for g in access.cabinet_groups(user).order_by('name'):
            subjects = Subject.objects.filter(group=g, teacher=user)
            deadlines = list(access.visible_deadlines(user).filter(group=g))
            past = [d for d in deadlines if d.due_at < now]
            students = list(access.group_students(g))
            expected = len(past) * len(students)
            done = Completion.objects.filter(deadline__in=past, student__profile__in=students).count()
            groups.append({'g': g, 'subjects': subjects, 'students': len(students), 'deadlines': len(deadlines),
                           'pct': round(done / expected * 100) if expected else None})
        return render(request, 'planner/teacher_groups.html', {'groups': groups})

    group = user.profile.group
    if group is None:
        return render(request, 'planner/group.html', {'group': None})
    deadlines = list(access.visible_deadlines(user).filter(group=group))
    return render(request, 'planner/group.html', {
        'group': group,
        'teachers': Profile.objects.filter(user__subjects__group=group).select_related('user').distinct(),
        'members': _members_with_progress(group, deadlines, now),
        'subjects': Subject.objects.filter(group=group).select_related('teacher').annotate(n=Count('deadlines')),
        'can_manage': access.can_manage_subjects(user),
    })


@cabinet_required
def group_connect(request):
    """Преподаватель подключает группу по коду старосты."""
    if not _is_teacher(request.user):
        raise Http404
    form = ConnectGroupForm(request.POST or None, teacher=request.user)
    if request.method == 'POST' and form.is_valid():
        subject = form.save()
        headmen = [p.user for p in Profile.objects.filter(group=subject.group, role=Profile.Role.HEADMAN)]
        teacher_name = request.user.get_full_name() or request.user.username
        services.notify(headmen, f'Преподаватель {teacher_name} подключился к группе по предмету «{subject.name}»',
                        '/group/')
        messages.success(request, f'Группа {subject.group} подключена, предмет «{subject.name}».')
        return redirect('planner:group_detail', pk=subject.group_id)
    return render(request, 'planner/form.html', {
        'form': form, 'title': 'Подключить группу', 'submit': 'Подключить',
        'hint': 'Попросите у старосты код группы. Если такой предмет в группе уже есть и у него нет преподавателя, '
                'он закрепится за вами; если нет, создастся новый.'})


@cabinet_required
def group_detail(request, pk):
    """Группа глазами преподавателя: его предметы в ней и сдачи каждого студента."""
    user = request.user
    if not _is_teacher(user) and not user.is_superuser:
        return redirect('planner:group')
    group = get_object_or_404(access.cabinet_groups(user), pk=pk)
    deadlines = list(access.visible_deadlines(user).filter(group=group))
    return render(request, 'planner/group_detail.html', {
        'group': group,
        'subjects': Subject.objects.filter(group=group, teacher=user) if _is_teacher(user) else group.subjects.all(),
        'members': _members_with_progress(group, deadlines, timezone.now()),
        'deadlines_count': len(deadlines),
    })


@cabinet_required
@require_POST
def subject_unlink(request, pk):
    """Преподаватель перестаёт вести предмет в группе; дедлайны остаются у группы."""
    subject = get_object_or_404(Subject, pk=pk, teacher=request.user)
    subject.teacher = None
    subject.save(update_fields=['teacher'])
    messages.success(request, f'Вы больше не ведёте «{subject.name}» в группе {subject.group}.')
    return redirect('planner:group')


@cabinet_required
def student_card(request, pk):
    """Карточка студента: что сдал, что с опозданием, что пропустил."""
    profile = get_object_or_404(Profile.objects.select_related('user', 'group').exclude(role=Profile.Role.TEACHER),
                                pk=pk, group__in=access.cabinet_groups(request.user))
    now = timezone.now()
    deadlines = list(access.visible_deadlines(request.user).filter(group=profile.group).order_by('-due_at'))
    comps = {c.deadline_id: c for c in Completion.objects.filter(student=profile.user, deadline__in=deadlines)}
    rows = []
    for d in deadlines:
        status = services.completion_status(d, comps.get(d.id), now)
        rows.append({'d': d, 'c': comps.get(d.id), 'status': status, 'label': services.STATUS_LABELS[status]})
    return render(request, 'planner/student_card.html', {
        'p': profile, 'rows': rows, 'summary': services.student_progress(profile.user, deadlines, now)})


# ---------- ведомость в Excel ----------

FILLS = {
    'ontime': PatternFill('solid', fgColor='E3F8C2'),
    'late': PatternFill('solid', fgColor='FFF1C7'),
    'missed': PatternFill('solid', fgColor='FFE0DA'),
}
SHEET_FORBIDDEN = str.maketrans({c: '-' for c in '[]:*?/\\'})


@cabinet_required
def stats_export(request):
    """Ведомость сдач: лист на каждую группу, строки студенты, столбцы дедлайны."""
    user, now = request.user, timezone.now()
    wb = Workbook()
    wb.remove(wb.active)
    for group in access.cabinet_groups(user).order_by('name'):
        deadlines = list(access.visible_deadlines(user).filter(group=group).order_by('due_at'))
        ws = wb.create_sheet(str(group.name).translate(SHEET_FORBIDDEN)[:31])
        head = ['Студент'] + [f'{d.title}\n{timezone.localtime(d.due_at):%d.%m}' for d in deadlines] + \
               ['Вовремя', 'С опозданием', 'Не сдано']
        ws.append(head)
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.alignment = Alignment(wrap_text=True, vertical='top')
        for p in access.group_students(group):
            comps = {c.deadline_id: c for c in Completion.objects.filter(student=p.user, deadline__in=deadlines)}
            statuses = [services.completion_status(d, comps.get(d.id), now) for d in deadlines]
            ws.append([p.user.get_full_name() or p.user.username]
                      + ['' if s == 'pending' else services.STATUS_LABELS[s] for s in statuses]
                      + [statuses.count('ontime'), statuses.count('late'), statuses.count('missed')])
            for col, s in enumerate(statuses, start=2):
                if s in FILLS:
                    ws.cell(row=ws.max_row, column=col).fill = FILLS[s]
        ws.column_dimensions['A'].width = 28
        for col in range(2, len(head) + 1):
            ws.column_dimensions[get_column_letter(col)].width = 16
        ws.row_dimensions[1].height = 48
        ws.freeze_panes = 'B2'
    if not wb.worksheets:
        wb.create_sheet('Пусто').append(['Групп пока нет'])
    buf = BytesIO()
    wb.save(buf)
    response = HttpResponse(buf.getvalue(),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    stamp = timezone.localdate(now).strftime('%d.%m.%Y')
    response['Content-Disposition'] = (f"attachment; filename=\"focusstudy-{stamp}.xlsx\"; "
                                       f"filename*=UTF-8''%D0%92%D0%B5%D0%B4%D0%BE%D0%BC%D0%BE%D1%81%D1%82%D1%8C-{stamp}.xlsx")
    return response
