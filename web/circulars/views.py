from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from .models import Circular


def circular_list(request):
    """Searchable, paginated list. The filters come from the query string: ?q=cash&year=2024"""
    query = request.GET.get("q", "").strip()
    year = request.GET.get("year", "")

    circulars = Circular.objects.all()
    if query:
        circulars = circulars.filter(
            Q(title__icontains=query) | Q(ref_no__icontains=query) | Q(keywords__icontains=query)
        )
    if year.isdigit():
        circulars = circulars.filter(date__year=int(year))

    page = Paginator(circulars, 20).get_page(request.GET.get("page"))
    years = [d.year for d in Circular.objects.dates("date", "year", order="DESC")]
    context = {"page": page, "query": query, "year": year, "years": years, "total": circulars.count()}
    return render(request, "circulars/list.html", context)


def circular_detail(request, pk):
    circular = get_object_or_404(Circular, pk=pk)
    return render(request, "circulars/detail.html", {"circular": circular})
