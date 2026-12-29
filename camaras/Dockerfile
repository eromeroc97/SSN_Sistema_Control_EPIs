FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY camara.py .
COPY fotos/ ./fotos/
RUN useradd --create-home appuser
USER appuser
CMD ["python", "camara.py"]
