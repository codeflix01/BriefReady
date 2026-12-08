FROM python:3.12-slim

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir "psycopg[binary]>=3.2.0"

COPY backend ./backend
COPY knowledge_base ./knowledge_base

WORKDIR /app/backend
ENV KNOWLEDGE_BASE_DIR=/app/knowledge_base

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
