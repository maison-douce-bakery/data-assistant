FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./
COPY instructions ./instructions

# Runs the unit tests: docker build --target test agent
FROM base AS test
COPY tests ./tests
RUN python -m unittest discover -s tests -v

FROM base AS runtime
RUN useradd --system --uid 10001 --no-create-home agent
USER 10001
EXPOSE 8123

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8123"]
