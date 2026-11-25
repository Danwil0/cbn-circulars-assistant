---
title: CBN Circulars Assistant
emoji: 📜
colorFrom: green
colorTo: yellow
sdk: gradio
sdk_version: 6.32.0
python_version: "3.12"
app_file: app.py
pinned: false
short_description: Cited answers from CBN circulars and Nigeria's 2025 tax laws
---

# CBN Circulars Assistant

A website where you ask questions about Central Bank of Nigeria circulars and Nigeria's 2025 tax laws, and get answers that point to the document and page they came from.

Built with Django, ChromaDB, BM25 and the Gemini API.

## How it works

1. The circulars (PDFs) are split into small passages.
2. Each passage is saved in two search indexes: one that matches by meaning (ChromaDB) and one that matches exact words (BM25).
3. When you ask a question, both indexes are searched and the results are combined.
4. The best six passages are sent to Gemini, which writes an answer and cites the passage behind each sentence.
5. Each citation is checked against the passage before the answer is shown.

Two searches are used because a question like "what is the cash withdrawal limit?" needs matching by meaning, while a reference number or an amount like N500,000 needs an exact match.

## Folders

| Folder | What is in it |
|---|---|
| `src/cbn_rag/` | The search and answer code |
| `web/` | The Django website |
| `data/` | The PDFs, the search index and the site database |
| `eval/` | Test questions for measuring answer quality |
| `tests/` | Automated tests |

## Setup (once)

You need Python 3.11 or newer and a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
py -3.12 -m venv .venv
```

```bash
.venv\Scripts\activate
```

```bash
pip install -e ".[dev,ocr]"
```

Copy `.env.example` to `.env` and put your key after `GEMINI_API_KEY=`.

## Run the website

```bash
.venv\Scripts\activate
```

```bash
python web/manage.py runserver
```

Open http://127.0.0.1:8000 and sign up.

To use the admin page at `/admin`, create an admin login first:

```bash
python web/manage.py createsuperuser
```

## Add or update circulars

Download the circulars from the CBN website:

```bash
cbn-rag fetch
```

Read the scanned ones (slow the first time, needs no API key):

```bash
cbn-rag ocr
```

Build the search indexes:

```bash
cbn-rag ingest
```

Update the list shown on the website:

```bash
python web/manage.py sync_circulars
```

The free Gemini plan allows 1,000 embeddings a day. The full library is about 4,600 passages, so `cbn-rag ingest` has to be run on five separate days. It stops by itself when the daily limit is reached and continues from the same place next time. Use `cbn-rag ingest --limit 900` to leave some of the day's limit for asking questions, and `cbn-rag ingest --only tax` to index the tax laws before anything else.

## Add other documents

The four 2025 tax laws (Nigeria Tax Act, Nigeria Tax Administration Act, Nigeria Revenue Service Act, Joint Revenue Board Act) are not on the CBN website, so they are listed by hand in `data/extra_documents.json`. To add another document, put the PDF in `data/raw/`, add an entry for it in that file, then run `cbn-rag ingest` and `python web/manage.py sync_circulars`.

## Website pages

| Page | Address |
|---|---|
| Home | `/` |
| Chat | `/chat/` |
| Circulars list | `/circulars/` |
| Sign up, log in | `/accounts/signup/`, `/accounts/login/` |
| Admin | `/admin/` |

## Main files

| File | What it does |
|---|---|
| `src/cbn_rag/catalogue.py` | Downloads circulars from the CBN website |
| `src/cbn_rag/parsing.py`, `ocr.py` | Read text out of the PDFs |
| `src/cbn_rag/chunking.py` | Splits text into passages |
| `src/cbn_rag/indexes.py` | The two search indexes |
| `src/cbn_rag/retrieval.py` | Combines the two searches |
| `src/cbn_rag/generation.py` | Sends passages to Gemini and gets the answer |
| `src/cbn_rag/citations.py` | Checks each citation |
| `src/cbn_rag/pipeline.py` | Runs all the steps in order |
| `web/chat/` | Chat page, saved conversations |
| `web/circulars/` | Circulars list and detail pages |
| `web/accounts/` | Sign up |
| `web/templates/`, `web/static/` | HTML, CSS and JavaScript |

## Technical choices

- **Passage size:** 1,200 characters with a 200-character overlap.
- **Combining results:** Reciprocal Rank Fusion. Each search gives its top 20, and a passage scores higher the nearer the top it is in either list.
- **Embeddings:** `gemini-embedding-001`, 768 dimensions.
- **Answer model:** `gemini-3.8-flash`, with `gemini-3.5-flash-lite` as backup if the first one fails.
- **Scanned PDFs:** about two-thirds of the circulars are scans, read with RapidOCR.
- **Citation check:** a sentence passes if most of its words and all of its numbers appear in the passage it cites.

## Put it online (Hugging Face Spaces)

The site runs on a free Hugging Face Space. Free Spaces run `app.py`, which starts the Django site; `requirements.txt` lists the packages it installs. The lines at the very top of this file tell Hugging Face how to run it. (The `Dockerfile` is for running it in Docker on your own machine; Docker Spaces need a paid plan.)

1. Create a new Space at https://huggingface.co/new-space. Choose **Gradio** and the **Blank** template, and the free CPU hardware.
2. In the Space's **Settings**, under **Variables and secrets**, add a secret named `GEMINI_API_KEY` with your Gemini key.
3. Log in from the terminal with an access token that has write permission (https://huggingface.co/settings/tokens):

```bash
hf auth login
```

4. Upload the project (replace `your-username/your-space`):

```bash
python upload_space.py your-username/your-space
```

The Space builds for a few minutes and then opens at `https://your-username-your-space.hf.space`.

Things to know:

- Accounts and chats are deleted whenever the Space restarts, because free Spaces do not keep files.
- Each user can ask 20 questions a day. Add a variable named `DAILY_QUESTION_LIMIT` in the Space's settings to change it.
- After indexing more documents, run the upload command again to update the Space.

## Testing

```bash
pytest
```

```bash
python web/manage.py test web
```

To measure answer quality, fill in `eval/questions.jsonl` and run:

```bash
cbn-rag eval
```

It reports how often the right circular is found by each search type (hit rate, recall, MRR). Add `--generate` to also score the written answers.

## Settings

All settings go in `.env`. Only `GEMINI_API_KEY` is required; the others are listed in `.env.example`.

## Not done yet

- Filtering answers by date
- Showing answers word by word as they are written

This is a personal study project and is not affiliated with the Central Bank of Nigeria or the Nigeria Revenue Service.
