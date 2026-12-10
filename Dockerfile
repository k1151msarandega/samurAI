# ---- stage 1: build the web front end (React + Vite) ----
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# ---- stage 2: FastAPI engine that also serves the built front end ----
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
# The Solara UI (ui/app.py) is no longer part of the image, so its heavy deps are skipped here. Local `pip install -r requirements.txt` is unchanged.
RUN grep -vE '^(solara|plotly|pandas|anywidget)' requirements.txt > requirements-api.txt && pip install --no-cache-dir -r requirements-api.txt
COPY atlas ./atlas
COPY data/graph.json ./data/graph.json
COPY data/explanations.json* ./data/
COPY data/remote/embeddings.json* ./data/remote/
COPY --from=web /web/dist ./web/dist
RUN mkdir -p /app/data/cache && chmod -R 777 /app/data
ENV PORT=7860
EXPOSE 7860
# Render / Cloud Run / HF Spaces set $PORT. One process serves the API (/api/*, plus the original routes) and the web app (/).
CMD ["sh", "-c", "uvicorn atlas.api:app --host 0.0.0.0 --port ${PORT}"]
