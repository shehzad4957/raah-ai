# RAAH AI service (FastAPI + Google ADK) for Cloud Run. Secrets come from Secret Manager as environment variables at runtime;
# Google credentials come from the service's attached service account (metadata server). Nothing secret is in the image.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Dependencies first (cached layer): the exact list from pyproject.toml, without installing the package itself, because the
# code reads prompts relative to its source folder (app/ next to prompts/).
COPY pyproject.toml ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > requirements.txt \
    && pip install -r requirements.txt

COPY app ./app
COPY prompts ./prompts
# Education Context Layer (D-043): reviewed terminology, geography and policies, validated at start-up.
COPY education-context ./education-context

RUN useradd --create-home --uid 10001 raah && chown -R raah /srv
USER raah

# Cloud Run provides PORT (8080). --proxy-headers so request logs show the client scheme; no secrets on the command line.
CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers"]
