FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY atlas ./atlas
COPY ui ./ui
COPY data/graph.json ./data/graph.json
COPY data/explanations.json* ./data/
ENV PORT=8080
# Solara UI (reads the engine in-process). The JSON API can run separately: uvicorn atlas.api:app
CMD ["sh", "-c", "solara run ui/app.py --host 0.0.0.0 --port ${PORT} --production"]
