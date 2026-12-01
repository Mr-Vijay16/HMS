from django import template
from django.utils.html import format_html

register = template.Library()

_BADGES = {
    "Paid": "bg-success",
    "Resolved": "bg-success",
    "Approved": "bg-success",
    "Pending": "bg-warning text-dark",
    "In Progress": "bg-info text-dark",
    "Rejected": "bg-danger",
    "AC": "bg-primary",
    "Non-AC": "bg-secondary",
}


@register.simple_tag
def status_badge(value):
    css = _BADGES.get(str(value), "bg-secondary")
    return format_html('<span class="badge rounded-pill {}">{}</span>', css, value)


@register.filter
def percent(part, whole):
    try:
        return int(round(float(part) * 100 / float(whole)))
    except (TypeError, ValueError, ZeroDivisionError):
        return 0
