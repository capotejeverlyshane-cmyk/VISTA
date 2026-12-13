FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NLTK_DATA=/usr/local/share/nltk_data
WORKDIR /vista/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && python -m nltk.downloader -d /usr/local/share/nltk_data punkt punkt_tab
COPY backend/ ./
COPY frontend/ /vista/frontend/
CMD ["sh", "-c", "exec uvicorn hosted:app --host 0.0.0.0 --port ${PORT:-8001}"]
