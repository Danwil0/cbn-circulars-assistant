from django.contrib import admin

from .models import Circular


@admin.register(Circular)
class CircularAdmin(admin.ModelAdmin):
    list_display = ["title", "ref_no", "date", "chunk_count"]
    list_filter = ["date"]
    search_fields = ["title", "ref_no", "keywords"]
    date_hierarchy = "date"
