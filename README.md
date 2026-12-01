# CBN Circulars Assistant

Question answering over Central Bank of Nigeria circulars and Nigeria's 2025 tax laws. Every answer cites the document and page it came from, and each citation is checked against the source text before it is shown.

**Live demo:** https://cbn-circulars-assistant.onrender.com (free tier, so the first request after a quiet period can take up to a minute)

**Stack:** Python 3.12, Django, ChromaDB, BM25 (`rank-bm25`), Gemini API, LangChain text splitters, PyMuPDF, RapidOCR, Docker, Render

![Home page](docs/images/home-light.png)

## Screenshots

| Answer with citations | Document library |
|---|---|
| ![Chat answer citing the Nigeria Tax Act with verified sources](docs/images/chat.png) | ![Searchable list of circulars and tax laws](docs/images/circulars.png) |

Each answer shows numbered citation chips, the result of the citation check, and the source passages with links to the original PDFs. The site supports light and dark themes.

## Features

- Hybrid retrieval: semantic search (Gemini embeddings in ChromaDB) combined with keyword search (BM25) using Reciprocal Rank Fusion
- Grounded answers with numbered citations down to page level
- Citation verification on every sentence, flagging statements or figures that don't appear in the cited passage
- Follow-up questions in a conversation are rewritten into standalone queries before retrieval
- OCR for scanned circulars, with cached results
- Django front end: accounts, saved chat history, searchable document library, admin
- Evaluation harness comparing dense, sparse and hybrid retrieval

## How it works

```mermaid
flowchart LR
    A[CBN website listing] --> B[PDF download]
    B --> C[Text extraction / OCR]
    C --> D[Page-aware chunking]
    D --> E[(ChromaDB<br/>Gemini embeddings)]
    D --> F[(BM25 index)]
    Q[User question] --> G[Query rewrite<br/>for follow-ups]
    G --> E
    G --> F
    E --> H[Reciprocal Rank Fusion]
    F --> H
    H --> I[Gemini answer<br/>with citations]
    I --> J[Citation check]
    J --> K[Answer + sources]
```

1. **Ingestion.** Circulars are pulled from the CBN website's public listing. PDFs are parsed page by page with PyMuPDF; pages without a text layer go through RapidOCR. Running headers, footers and page numbers are stripped.
2. **Chunking.** Text is split into 1,200-character chunks with 200 characters of overlap, keeping track of page numbers. Each chunk is prefixed with its document title and reference number before indexing.
3. **Indexing.** Chunks are embedded with `gemini-embedding-001` (768 dimensions) and stored in ChromaDB, and indexed separately with BM25.
4. **Retrieval.** Both indexes return their top 20 candidates, which are merged with Reciprocal Rank Fusion (k = 60). The top 6 go to the model.
5. **Generation.** Gemini answers from the retrieved passages only, citing a source on every sentence, and returns a fixed token when the passages don't contain the answer.
6. **Verification.** Each sentence must cite a real source, share most of its content words with it, and contain only figures that appear in it.

Keyword search matters for this kind of text: reference numbers such as `BSD/DIR/PUB/LAB/015/073` and amounts such as `N500,000` are matched poorly by embeddings alone.

## Project structure

```
src/cbn_rag/      retrieval and generation engine (standalone package with a CLI)
web/              Django project: pages, accounts, circulars, chat
data/             document catalogue and search index (PDFs are not committed)
docs/images/      screenshots
eval/             evaluation questions
tests/            engine tests
```

| Module | Purpose |
|---|---|
| `catalogue.py` | Fetches the CBN circulars listing and downloads PDFs |
| `parsing.py`, `ocr.py` | PDF text extraction and OCR |
| `chunking.py` | Page-aware chunking |
| `indexes.py` | ChromaDB and BM25 indexes |
| `retrieval.py` | Hybrid search and rank fusion |
| `generation.py` | Prompting and Gemini calls |
| `citations.py` | Citation verification |
| `pipeline.py` | Ingestion and question answering |
| `evaluation.py` | Retrieval and answer metrics |

## Running locally

Requires Python 3.11+ and a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev,ocr]"
```

Copy `.env.example` to `.env` and set `GEMINI_API_KEY`. Then:

```bash
python web/manage.py migrate
python web/manage.py sync_circulars
python web/manage.py runserver
```

The site runs at http://127.0.0.1:8000. Run `python web/manage.py createsuperuser` to use `/admin`.

## Building the index

```bash
cbn-rag fetch                         # download circulars from cbn.gov.ng
cbn-rag ocr                           # OCR scanned pages (cached in data/ocr)
cbn-rag ingest                        # embed and index new chunks
python web/manage.py sync_circulars   # refresh the document list in the site
```

Ingestion is incremental: chunk IDs are content hashes, so only new or changed chunks are embedded. The Gemini free tier allows 1,000 embedding requests a day, so a full build of the library (about 4,600 chunks) is spread over several runs. `ingest` stops cleanly when the daily quota is reached and resumes on the next run. Options: `--limit N` caps the number of chunks embedded, and `--only tax` restricts a run to matching files.

Documents that aren't on the CBN website, such as the four 2025 tax Acts, are listed in `data/extra_documents.json`.

## Deployment

The app is packaged as a Docker image. The `Dockerfile` installs the package, copies the Django project and the prebuilt search index, collects static files, and starts gunicorn. On start-up it runs migrations and loads the document list into the database.

It is deployed on Render as a free Docker web service, defined in `render.yaml`. Render builds the image from this repository on every push to `main`. `GEMINI_API_KEY` is set in Render's dashboard, and `DJANGO_SECRET_KEY` is generated by Render.

Hugging Face Spaces was the original target, but Docker Spaces now require a paid plan, so the app moved to Render.

Free-tier limitations:

- The service sleeps after about 15 minutes without traffic.
- SQLite lives on the container's disk, so accounts and chat history reset on each deploy or restart.
- Each user can ask 20 questions a day (`DAILY_QUESTION_LIMIT`), to stay within the Gemini free quota.

To run the same image locally:

```bash
docker compose up --build
```

## Evaluation

Add questions to `eval/questions.jsonl` with their expected source documents and required facts, then run:

```bash
cbn-rag eval               # retrieval: hit@k, recall@k, MRR for dense, sparse and hybrid
cbn-rag eval --generate    # also scores answers: fact recall, citation precision and coverage
```

## Tests

```bash
pytest
python web/manage.py test web
```

Both suites run offline using fake embeddings and canned answers.

## Configuration

Settings are read from environment variables or `.env`. Only `GEMINI_API_KEY` is required; see `.env.example` for the rest (models, chunk size, retrieval depth, fusion method).

| Variable | Default |
|---|---|
| `CBN_RAG_GENERATION_MODEL` | `gemini-3.8-flash` (falls back to `gemini-3.5-flash-lite` on errors or timeouts) |
| `CBN_RAG_EMBEDDING_MODEL` | `gemini-embedding-001` |
| `CBN_RAG_CHUNK_SIZE` / `CBN_RAG_CHUNK_OVERLAP` | `1200` / `200` |
| `CBN_RAG_CANDIDATE_K` / `CBN_RAG_TOP_K` | `20` / `6` |
| `CBN_RAG_FUSION` | `rrf` (or `weighted`) |
| `DAILY_QUESTION_LIMIT` | `0` locally (unlimited), `20` in the Docker image |

## Roadmap

- Cross-encoder re-ranking of the fused candidates
- Date filters (for example, circulars issued after 2024)
- Streaming responses

## Disclaimer

Independent project, not affiliated with the Central Bank of Nigeria or the Nigeria Revenue Service. Answers are generated automatically and should be checked against the cited source.
