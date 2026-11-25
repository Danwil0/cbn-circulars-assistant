FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CBN_RAG_OCR=false \
    DAILY_QUESTION_LIMIT=20

RUN useradd --create-home --uid 1000 user
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install . chromadb==1.5.9

COPY web ./web
COPY data/catalogue.json data/extra_documents.json ./data/
COPY data/index ./data/index

RUN mkdir -p data/raw \
    && DJANGO_DEBUG=0 DJANGO_SECRET_KEY=build-only python web/manage.py collectstatic --noinput \
    && chown -R user:user /app
USER user

EXPOSE 7860

# Render tells the app which port to use through PORT; elsewhere it is 7860.

# Create the database tables, load the list of documents, then start the site.
CMD python web/manage.py migrate --noinput \
    && python web/manage.py sync_circulars \
    && exec gunicorn --chdir web config.wsgi --bind 0.0.0.0:${PORT:-7860} --workers 1 --threads 4 --timeout 120
