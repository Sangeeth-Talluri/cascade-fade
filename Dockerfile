# CascadeFade — paper-trading liquidation desk. PAPER ONLY: this image
# reads public market data and simulates trades. It holds no keys and
# cannot place a real order.
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY config.json main.py run.sh ./
COPY desk/ ./desk/

# The dashboard binds all interfaces inside the container; the compose
# file / your -p mapping decides what the host exposes (compose maps it
# to host 127.0.0.1 only, so the desk stays local by default).
ENV CASCADEFADE_BIND=0.0.0.0
EXPOSE 8787

# Paper wallet + JSONL records persist here — mount a volume to keep them.
VOLUME ["/app/data"]

CMD ["python", "main.py"]
