FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY data ./data
COPY src ./src
COPY tests ./tests
COPY Makefile README.md SUBMISSION.md ./

CMD ["sh", "-c", "pytest -q && python -m src.cli run-all --count 500 --seed 42"]
