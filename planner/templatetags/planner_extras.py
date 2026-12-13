from django import template
from django.utils import timezone

register = template.Library()


def plural(n, one, few, many):
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


@register.filter
def ru_plural(n, forms):
    """{{ n|ru_plural:"дедлайн,дедлайна,дедлайнов" }}"""
    one, few, many = forms.split(',')
    return plural(int(n), one, few, many)


@register.filter
def rel(due):
    """Сколько осталось до срока: «через 5 ч», «через 2 дня», «просрочено на 1 день»."""
    if due is None:
        return ''
    delta = due - timezone.now()
    sec = int(delta.total_seconds())
    past = sec < 0
    sec = abs(sec)
    if sec < 3600:
        text = f'{max(1, sec // 60)} мин'
    elif sec < 86400:
        text = f'{sec // 3600} ч'
    else:
        d = sec // 86400
        text = f'{d} {plural(d, "день", "дня", "дней")}'
    return f'просрочено на {text}' if past else f'через {text}'
