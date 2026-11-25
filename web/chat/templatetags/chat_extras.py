"""Template filters for the chat. Load them in a template with {% load chat_extras %}."""

import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

_CITATION = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_LIST_ITEM = re.compile(r"^(?:[-*•]|\d{1,2}[.)])\s+")


def _chips(match: re.Match) -> str:
    numbers = re.split(r"\s*[,;]\s*", match.group(1))
    return "".join(f'<button type="button" class="cite" data-n="{n}" title="Show source {n}">{n}</button>' for n in numbers)


@register.filter
def render_answer(text: str) -> str:
    """Turn the model's plain text into safe HTML: paragraphs, lists, bold, and [n] as source chips."""
    blocks, items = [], []

    def flush():
        if items:
            blocks.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
            items.clear()

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        is_item = bool(_LIST_ITEM.match(line))
        html = escape(_LIST_ITEM.sub("", line))  # escape first, so the model can't inject HTML
        html = _CITATION.sub(_chips, _BOLD.sub(r"<strong>\1</strong>", html))
        if is_item:
            items.append(html)
        else:
            flush()
            blocks.append(f"<p>{html}</p>")
    flush()
    return mark_safe("".join(blocks))


@register.filter
def pages(source: dict) -> str:
    first, last = source["pages"]
    return f"p. {first}" if first == last else f"pp. {first}–{last}"
