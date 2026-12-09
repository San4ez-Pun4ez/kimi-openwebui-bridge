FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py .

ENV BRIDGE_STORE_PATH=/data
VOLUME /data

CMD ["python", "server.py"]
