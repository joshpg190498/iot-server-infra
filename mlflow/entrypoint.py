"""Start the MLflow server.

1. Map the S3_* settings to the names boto3 and MLflow expect.
2. Wait for Postgres and create the MLflow database if it does not exist
   (works on an existing Postgres volume, no manual SQL needed).
3. Start `mlflow server`.

`docker compose run --rm mlflow check` runs check_infra.py instead.
Any other command is executed as given.
"""

import os
import sys
import time
from urllib.parse import quote

import psycopg2
from psycopg2 import sql


def env(name, default=""):
    return os.environ.get(name, default).strip()


def set_s3_env():
    # boto3 reads these names. An empty endpoint means AWS S3.
    os.environ["AWS_ACCESS_KEY_ID"] = env("S3_ACCESS_KEY_ID")
    os.environ["AWS_SECRET_ACCESS_KEY"] = env("S3_SECRET_ACCESS_KEY")
    os.environ["AWS_DEFAULT_REGION"] = env("S3_REGION", "us-east-1")
    if env("S3_ENDPOINT_URL"):
        os.environ["MLFLOW_S3_ENDPOINT_URL"] = env("S3_ENDPOINT_URL")


def pg_connect(dbname):
    return psycopg2.connect(host=env("POSTGRES_HOST", "postgresql"),
                            port=int(env("POSTGRES_PORT", "5432")),
                            user=env("POSTGRES_USER"), password=env("POSTGRES_PASSWORD"),
                            dbname=dbname, connect_timeout=5)


def ensure_database():
    name = env("MLFLOW_DB", "mlflow")
    for attempt in range(30):
        try:
            conn = pg_connect(env("POSTGRES_DB"))
            break
        except psycopg2.OperationalError as err:
            print(f"[mlflow] esperando a Postgres ({attempt + 1}/30): {err}".strip())
            time.sleep(2)
    else:
        sys.exit("[mlflow] ERROR: Postgres no responde")
    conn.autocommit = True  # CREATE DATABASE cannot run inside a transaction
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
        if cur.fetchone() is None:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            print(f"[mlflow] base de datos '{name}' creada")
        else:
            print(f"[mlflow] base de datos '{name}' ya existe")
    conn.close()
    return name


def backend_uri(dbname):
    user = quote(env("POSTGRES_USER"), safe="")
    password = quote(env("POSTGRES_PASSWORD"), safe="")
    host, port = env("POSTGRES_HOST", "postgresql"), env("POSTGRES_PORT", "5432")
    # MLflow 3 needs the driver in the scheme; psycopg2 is installed in the image.
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{dbname}"


def main():
    set_s3_env()
    args = sys.argv[1:]
    if args[:1] == ["check"]:
        os.execvp("python", ["python", "/app/check_infra.py", *args[1:]])
    if args:
        os.execvp(args[0], args)

    dbname = ensure_database()
    cmd = [
        "mlflow", "server",
        "--backend-store-uri", backend_uri(dbname),
        "--serve-artifacts",
        "--artifacts-destination", env("MLFLOW_ARTIFACTS_DESTINATION", "s3://mlflow"),
        "--host", "0.0.0.0",
        "--port", "5000",
        "--workers", env("MLFLOW_WORKERS", "2"),
    ]
    if env("MLFLOW_ALLOWED_HOSTS"):
        cmd += ["--allowed-hosts", env("MLFLOW_ALLOWED_HOSTS")]
    print("[mlflow] iniciando servidor en el puerto 5000")
    os.execvp(cmd[0], cmd)


if __name__ == "__main__":
    main()
