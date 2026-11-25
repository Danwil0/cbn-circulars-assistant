from django.db import models
from django.urls import reverse


class Circular(models.Model):
    """One CBN circular. Rows are loaded from data/catalogue.json by `manage.py sync_circulars`."""

    cbn_id = models.IntegerField(unique=True, help_text="The circular's id on cbn.gov.ng")
    ref_no = models.CharField("reference", max_length=120, blank=True)
    title = models.CharField(max_length=500)
    date = models.DateField(null=True, blank=True)
    audience = models.CharField(max_length=500, blank=True)
    keywords = models.CharField(max_length=500, blank=True)
    url = models.URLField(max_length=600, help_text="The PDF on cbn.gov.ng")
    filename = models.CharField(max_length=200, unique=True, help_text="File name inside data/raw")
    filesize = models.PositiveIntegerField(default=0)
    chunk_count = models.PositiveIntegerField(default=0, help_text="Chunks in the search index; 0 = not indexed")

    class Meta:
        ordering = ["-date", "-cbn_id"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("circulars:detail", args=[self.pk])

    @property
    def is_indexed(self):
        return self.chunk_count > 0

    @property
    def keyword_list(self):
        return [k.strip() for k in self.keywords.split(",") if k.strip()]
