# Build context: repository root (the image needs samples/ next to backend/).
FROM python:3.12-slim

ARG MODEL_BACKEND=mock
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY backend/requirements.txt backend/requirements-local.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt \
 && if [ "$MODEL_BACKEND" = "local" ]; then pip install --no-cache-dir -r backend/requirements-local.txt; fi

COPY backend backend
COPY samples samples

RUN useradd --create-home app && mkdir -p /data /home/app/.cache && chown app /data /home/app/.cache
USER app
EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
