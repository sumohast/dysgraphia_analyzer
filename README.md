# Dysgraphia Analyzer

A Persian typing and written-error analysis application for descriptive educational review. Results do not establish a medical diagnosis.

## Run locally

Use Python 3.12 and create a virtual environment.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Set `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` in `.env` for an OpenAI-compatible provider. Optional settings are described in `.env.example`. Then start the application.

```bash
uvicorn app:app --reload
```

Open the local address printed by Uvicorn. Free writing analysis requires the configured model. Practice comparison is deterministic and does not call the model. Optional teaching materials can be placed in `sources/` as UTF-8 `.txt` or `.md` files.

## Project layout

- `app.py` provides the FastAPI routes and model integration.
- `core/normalizer.py` normalizes Persian text while retaining the original.
- `core/error_analyzer.py` classifies differences and compares practice text.
- `core/model_results.py` reconciles model-proposed errors with the written text.
- `core/typing_engine.py` computes descriptive timing and correction metrics.
- `core/analytics.py`, `core/targets.py`, and `core/effectiveness.py` summarize sessions and practice patterns.
- `core/storage.py` stores session summaries in SQLite.
- `static/index.html` contains the browser interface.

## Tests

```bash
python -m pytest -q
```

The tests cover normalization, error classification, typing metrics, session storage, targets, and practice analysis. Model suggestions are not guaranteed to be linguistically correct even when the proposed written word occurs in the text. Teachers should review suggestions and generated practice sentences. Typing metrics assume end-of-text editing when attributing deletions to keys.
