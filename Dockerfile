# Một image chạy cả API (FastAPI) lẫn giao diện web đã build. Đồ thị nằm trong Neo4j (service neo4j).
#   docker compose up --build     → http://localhost:8000
# ---------- bước 1: build giao diện ----------
FROM node:20.18-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---------- bước 2: API Python ----------
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY dcg/ dcg/
COPY server/ server/
COPY scripts/ scripts/
COPY --from=web /web/dist web/dist
# data/ được gắn từ máy (volume) để nhãn, log và đồ thị sống nằm ngay trong repo của bạn
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8000"]
