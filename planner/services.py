"""Общая логика, которую вызывают и страницы, и REST API: уведомления, проверка файлов, календарь .ics."""
from datetime import date, timedelta, timezone as dt_timezone

from django.conf import settings
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile

from .models import Notification

# ---------- уведомления ----------


def group_students(group, exclude=None):
    users = [p.user for p in Profile.objects.filter(group=group).exclude(role=Profile.Role.TEACHER).select_related('user')]
    return [u for u in users if u != exclude]


def notify(users, text, link=''):
    Notification.objects.bulk_create([Notification(user=u, text=text[:255], link=link) for u in users])


def deadline_link(deadline):
    return reverse('planner:deadline_detail', args=[deadline.pk])


def fmt(dt):
    return timezone.localtime(dt).strftime('%d.%m %H:%M')


def on_deadline_created(deadline, author):
    notify(group_students(deadline.group, exclude=author),
           f'Новый дедлайн по предмету «{deadline.subject.name}»: {deadline.title}, до {fmt(deadline.due_at)}',
           deadline_link(deadline))


def on_deadline_changed(deadline, old_due, old_title, author):
    """Сообщаем группе, только если поменялись срок или название."""
    if old_due == deadline.due_at and old_title == deadline.title:
        return
    if old_due != deadline.due_at:
        text = f'Срок «{deadline.title}» изменён: было {fmt(old_due)}, стало {fmt(deadline.due_at)}'
    else:
        text = f'Дедлайн «{old_title}» переименован в «{deadline.title}»'
    notify(group_students(deadline.group, exclude=author), text, deadline_link(deadline))


def on_deadline_deleted(group, title, author):
    notify(group_students(group, exclude=author), f'Дедлайн «{title}» отменён')


def on_comment(comment):
    """Вопрос под дедлайном видит автор дедлайна и все, кто уже писал в обсуждении."""
    d = comment.deadline
    users = {d.created_by} if d.created_by else set()
    users |= {c.author for c in d.comments.exclude(author=comment.author).select_related('author')}
    users.discard(comment.author)
    notify(users, f'{comment.author.get_full_name() or comment.author.username} спрашивает про «{d.title}»',
           deadline_link(d) + '#comments')


# ---------- файлы ----------

# Разрешённые типы: расширение → допустимые сигнатуры начала файла (проверяем содержимое, а не только имя)
SIGNATURES = {
    'pdf': [b'%PDF'],
    'docx': [b'PK\x03\x04'], 'pptx': [b'PK\x03\x04'], 'xlsx': [b'PK\x03\x04'], 'zip': [b'PK\x03\x04'],
    'png': [b'\x89PNG\r\n\x1a\n'],
    'jpg': [b'\xff\xd8\xff'], 'jpeg': [b'\xff\xd8\xff'],
    'txt': None,  # обычный текст: проверяем, что это UTF-8 без нулевых байтов
}


def validate_upload(f):
    name = f.name or ''
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if ext not in SIGNATURES:
        raise ValidationError('Можно загрузить PDF, DOCX, PPTX, XLSX, ZIP, PNG, JPG или TXT.')
    if f.size > settings.ATTACHMENT_MAX_SIZE:
        raise ValidationError(f'Файл больше {settings.ATTACHMENT_MAX_SIZE // (1024 * 1024)} МБ.')
    if f.size == 0:
        raise ValidationError('Файл пустой.')
    head = f.read(2048)
    f.seek(0)
    sigs = SIGNATURES[ext]
    if sigs is None:
        try:
            head.decode('utf-8')
        except UnicodeDecodeError:
            raise ValidationError('Текстовый файл должен быть в кодировке UTF-8.')
        if b'\x00' in head:
            raise ValidationError('Содержимое файла не похоже на текст.')
    elif not any(head.startswith(s) for s in sigs):
        raise ValidationError('Содержимое файла не совпадает с его расширением.')
    return ext


# ---------- календарь .ics (RFC 5545) ----------

def ics_escape(text):
    return (text or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def ics_dt(dt):
    return dt.astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def fold(line):
    """Строки длиннее 75 байт переносятся с пробелом в начале продолжения."""
    raw, out = line.encode('utf-8'), []
    while len(raw) > 75:
        cut = 75
        while (raw[cut] & 0xC0) == 0x80:  # не режем символ UTF-8 посередине
            cut -= 1
        out.append(raw[:cut].decode('utf-8'))
        raw = b' ' + raw[cut:]
    out.append(raw.decode('utf-8'))
    return '\r\n'.join(out)


def build_ics(deadlines, calendar_name='FocusStudy'):
    now = ics_dt(timezone.now())
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//FocusStudy//RU', 'CALSCALE:GREGORIAN',
             f'X-WR-CALNAME:{ics_escape(calendar_name)}']
    for d in deadlines:
        lines += [
            'BEGIN:VEVENT',
            f'UID:deadline-{d.pk}@focusstudy',
            f'DTSTAMP:{now}',
            f'DTSTART:{ics_dt(d.due_at)}',
            f'DTEND:{ics_dt(d.due_at)}',
            f'SUMMARY:{ics_escape(f"{d.title} ({d.subject.name})")}',
            f'DESCRIPTION:{ics_escape(d.description)}',
            'BEGIN:VALARM', 'TRIGGER:-P1D', 'ACTION:DISPLAY', f'DESCRIPTION:{ics_escape("Завтра срок: " + d.title)}',
            'END:VALARM',
            'END:VEVENT',
        ]
    lines.append('END:VCALENDAR')
    return '\r\n'.join(fold(line) for line in lines) + '\r\n'


# ---------- активность: данные для графиков ----------

def semester_bounds(today):
    """Начало текущего семестра и его название: осенний с 1 сентября, весенний с 1 февраля."""
    if today.month >= 9:
        return date(today.year, 9, 1), 'осенний семестр'
    if today.month == 1:
        return date(today.year - 1, 9, 1), 'осенний семестр'
    return date(today.year, 2, 1), 'весенний семестр'


def daily_completions(completions, start, end):
    """Сдачи по дням от start до end включительно: всего, вовремя и с опозданием."""
    buckets = {}
    for c in completions.select_related('deadline'):
        day = timezone.localdate(c.done_at)
        if start <= day <= end:
            b = buckets.setdefault(day, [0, 0])
            b[0 if c.on_time else 1] += 1
    days, day = [], start
    while day <= end:
        ontime, late = buckets.get(day, (0, 0))
        days.append({'date': day.isoformat(), 'count': ontime + late, 'ontime': ontime, 'late': late})
        day += timedelta(days=1)
    return days


def rhythm(days):
    """Короткая сводка по сдачам: доля вовремя, лучший день, число активных дней."""
    total = sum(d['count'] for d in days)
    if not total:
        return {'total': 0, 'ontime_pct': 0, 'best': None, 'best_count': 0, 'active': 0}
    best = max(days, key=lambda d: d['count'])
    return {
        'total': total,
        'ontime_pct': round(sum(d['ontime'] for d in days) / total * 100),
        'best': date.fromisoformat(best['date']),
        'best_count': best['count'],
        'active': sum(1 for d in days if d['count']),
    }


# ---------- успеваемость студента ----------

def completion_status(deadline, completion, now):
    """Статус сдачи: вовремя, с опозданием, не сдано (срок прошёл) или ещё не срок."""
    if completion is not None:
        return 'ontime' if completion.on_time else 'late'
    return 'missed' if deadline.due_at < now else 'pending'


STATUS_LABELS = {'ontime': 'вовремя', 'late': 'с опозданием', 'missed': 'не сдано', 'pending': 'ещё не срок'}


def student_progress(user, deadlines, now):
    """Сколько сдано вовремя, с опозданием и пропущено по списку дедлайнов."""
    from .models import Completion
    comps = {c.deadline_id: c for c in Completion.objects.filter(student=user, deadline__in=deadlines)}
    counts = {'ontime': 0, 'late': 0, 'missed': 0, 'pending': 0}
    for d in deadlines:
        counts[completion_status(d, comps.get(d.id), now)] += 1
    counts['done'] = counts['ontime'] + counts['late']
    return counts
