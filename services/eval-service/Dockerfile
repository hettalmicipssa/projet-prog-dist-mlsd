FROM python:3.12-slim AS builder

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY services/eval-service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto ./proto
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. proto/evaluation.proto

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    HOME=/tmp

RUN groupadd -g 10001 appgroup && \
    useradd -u 10001 -g appgroup -s /usr/sbin/nologin -M appuser && \
    mkdir -p /app && \
    chown -R appuser:appgroup /app

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /build/proto ./proto
COPY services/eval-service/app ./app

USER 10001
EXPOSE 50051 8081

CMD ["python", "-m", "app.server"]
