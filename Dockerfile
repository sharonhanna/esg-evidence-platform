FROM python:3.11-slim

# Non-root user (required by Hugging Face Spaces, good practice everywhere)
RUN useradd -m -u 1000 user
WORKDIR /app
RUN chown user:user /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ESG_DATA_DIR=/tmp/esg_data \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user:user . .
USER user

# Hugging Face Spaces -> 7860 (default app_port); Render/Cloud Run inject $PORT
EXPOSE 7860 8501 8000
CMD ["sh", "-c", "streamlit run streamlit_app.py --server.port=${PORT:-7860} --server.address=0.0.0.0 --server.headless=true --server.enableXsrfProtection=false --server.enableCORS=false"]
