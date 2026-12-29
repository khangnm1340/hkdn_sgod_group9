# Backend image: Python 3.12 + project dependencies + gunicorn.
# The source code itself is mounted from the repo at runtime (see compose.prod.yaml),
# so `git pull` + restart is enough to deploy new backend code.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN pip install --no-cache-dir uv
COPY pyproject.toml ./
RUN uv pip install --system --no-cache -r pyproject.toml "gunicorn>=23"

COPY . .

EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "8", "--timeout", "300"]
