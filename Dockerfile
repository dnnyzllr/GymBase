FROM python:3.12-slim

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend backend
COPY frontend frontend

ENV HOST=0.0.0.0 \
    PORT=5000
EXPOSE 5000
CMD ["python", "backend/app.py"]
