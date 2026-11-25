import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_POST

from circulars.models import Circular

from . import services
from .models import Conversation, Message

EXAMPLE_QUESTIONS = [
    "What are the new minimum capital requirements for banks?",
    "What are the cash withdrawal limits for individuals and corporates?",
    "What must a company do to get a Payment Service Bank licence?",
    "What charges can banks apply to electronic transfers?",
    "Who has to pay personal income tax under the Nigeria Tax Act?",
    "What does the Nigeria Tax Act say about value added tax?",
]


@login_required
def chat(request, pk=None):
    """The chat page: a new, empty chat (/chat/) or an existing conversation (/chat/12/)."""
    conversation = get_object_or_404(Conversation, pk=pk, user=request.user) if pk else None
    context = {
        "conversations": request.user.conversations.all()[:40],
        "conversation": conversation,
        "thread": conversation.messages.all() if conversation else [],
        "prefill": request.GET.get("q", "")[:1000],
        "examples": EXAMPLE_QUESTIONS,
    }
    return render(request, "chat/chat.html", context)


@login_required
@require_POST
def ask(request):
    """Called by chat.js. Saves the question, gets an answer, and returns both as HTML."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid request."}, status=400)
    question = " ".join(str(data.get("question", "")).split())
    if not 2 <= len(question) <= 1000:
        return JsonResponse({"error": "Questions must be between 2 and 1,000 characters."}, status=400)

    limit = settings.DAILY_QUESTION_LIMIT
    if limit:
        asked_today = Message.objects.filter(
            conversation__user=request.user, role=Message.USER, created_at__date=timezone.localdate()
        ).count()
        if asked_today >= limit:
            return JsonResponse({"error": f"You have reached today's limit of {limit} questions. Come back tomorrow."}, status=429)

    if data.get("conversation_id"):
        conversation = get_object_or_404(Conversation, pk=data["conversation_id"], user=request.user)
    else:
        conversation = Conversation.objects.create(user=request.user, title=question[:120])

    history = conversation.history()
    user_message = Message.objects.create(conversation=conversation, role=Message.USER, content=question)
    try:
        result = services.ask(question, history)
        reply = Message.objects.create(
            conversation=conversation,
            role=Message.ASSISTANT,
            content=result["answer"],
            sources=_link_circulars(result["sources"]),
            verification=result["verification"],
            abstained=result["abstained"],
        )
    except services.RagUnavailable as exc:
        reply = Message.objects.create(
            conversation=conversation, role=Message.ASSISTANT, content=str(exc), is_error=True
        )
    conversation.save()  # bumps updated_at so the chat moves to the top of the sidebar

    html = "".join(render_to_string("chat/_message.html", {"message": m}) for m in (user_message, reply))
    return JsonResponse(
        {
            "conversation_id": conversation.pk,
            "title": conversation.title,
            "url": conversation.get_absolute_url(),
            "html": html,
        }
    )


@login_required
@require_POST
def delete(request, pk):
    get_object_or_404(Conversation, pk=pk, user=request.user).delete()
    return redirect("chat:new")


def _link_circulars(sources: list[dict]) -> list[dict]:
    """Add each source's page on this site, so the answer can link to it."""
    ids = dict(Circular.objects.filter(filename__in=[s["source"] for s in sources]).values_list("filename", "pk"))
    for source in sources:
        source["circular_id"] = ids.get(source["source"])
    return sources
