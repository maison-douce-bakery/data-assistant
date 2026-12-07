FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS base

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
