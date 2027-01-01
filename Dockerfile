# Ready for Google Cloud Run deployment when Owner approves publishing.
# Do NOT deploy without explicit Owner authorization.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    AUTH_MODE=google \
    DATABASE_BACKEND=firestore \
    PORT=8080

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt google-cloud-firestore firebase-admin

COPY backend/ ./backend/
COPY frontend/ ./frontend/

# Non-root runtime user
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
