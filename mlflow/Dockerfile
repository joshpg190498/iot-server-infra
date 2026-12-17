# MLflow tracking server for fedsbc: Postgres for metadata, S3 (Garage or AWS) for artifacts.
FROM python:3.12-slim

ARG MLFLOW_VERSION=3.18.1
RUN pip install --no-cache-dir \
        "mlflow==${MLFLOW_VERSION}" \
        "psycopg2-binary==2.9.13" \
        "boto3==1.44.21"

WORKDIR /app
COPY entrypoint.py check_infra.py aws-config /app/

# Garage needs path-style S3 addresses (http://host:3900/bucket/key).
# No usage telemetry to external hosts (OT/IT: the server only talks to known systems)
ENV AWS_CONFIG_FILE=/app/aws-config \
    MLFLOW_DISABLE_AGENT_HINT=1 \
    MLFLOW_DISABLE_TELEMETRY=true \
    DO_NOT_TRACK=true \
    PYTHONUNBUFFERED=1

EXPOSE 5000
ENTRYPOINT ["python", "/app/entrypoint.py"]
