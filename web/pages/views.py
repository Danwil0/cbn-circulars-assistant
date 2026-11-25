from django.db.models import Max, Min
from django.shortcuts import render

from chat.views import EXAMPLE_QUESTIONS
from circulars.models import Circular

# Short chip labels for the landing page, one per example question, in the same order.
TOPIC_LABELS = ["Bank recapitalisation", "Cash withdrawal limits", "Payment service banks", "Transfer charges", "Income tax", "VAT"]
HERO_TOPICS = (0, 1, 4, 5)  # the four shown beside the headline


def home(request):
    stats = Circular.objects.aggregate(first=Min("date"), last=Max("date"))
    context = {
        "circular_count": Circular.objects.count(),
        "first_year": stats["first"].year if stats["first"] else None,
        "last_year": stats["last"].year if stats["last"] else None,
        "latest": Circular.objects.all()[:5],
        "examples": EXAMPLE_QUESTIONS,
        "topics": [(TOPIC_LABELS[i], EXAMPLE_QUESTIONS[i]) for i in HERO_TOPICS],
    }
    return render(request, "pages/home.html", context)
