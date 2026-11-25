"""python web/manage.py sync_circulars

Copies data/catalogue.json into the database so the site can list the circulars,
and records how many indexed chunks each one has. Safe to run as often as you like.
"""

import json
from collections import Counter
from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand

from cbn_rag.catalogue import load_catalogue
from circulars.models import Circular


class Command(BaseCommand):
    help = "Load the downloaded circulars (data/catalogue.json) into the site's database."

    def handle(self, *args, **options):
        entries = load_catalogue(settings.RAG_CATALOGUE)
        if not entries:
            self.stderr.write("No catalogue found. Run `cbn-rag fetch` first.")
            return

        chunks_per_file = Counter()
        chunks_path = settings.RAG_INDEX_DIR / "chunks.jsonl"
        if chunks_path.exists():
            with chunks_path.open(encoding="utf-8") as f:
                chunks_per_file.update(json.loads(line)["source"] for line in f if line.strip())

        for e in entries:
            Circular.objects.update_or_create(
                cbn_id=e.cbn_id,
                defaults={
                    "ref_no": e.ref_no[:120],
                    "title": e.title[:500],
                    "date": date.fromisoformat(e.date) if e.date else None,
                    "audience": e.audience[:500],
                    "keywords": e.keywords[:500],
                    "url": e.url,
                    "filename": e.filename,
                    "filesize": e.filesize,
                    "chunk_count": chunks_per_file.get(e.filename, 0),
                },
            )
        removed, _ = Circular.objects.exclude(cbn_id__in=[e.cbn_id for e in entries]).delete()
        indexed = sum(1 for e in entries if chunks_per_file.get(e.filename))
        self.stdout.write(
            self.style.SUCCESS(f"{len(entries)} circulars synced ({indexed} indexed, {removed} removed).")
        )
