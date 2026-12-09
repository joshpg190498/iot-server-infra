"""End-to-end check of the fedsbc storage and tracking stack.

    docker compose run --rm mlflow check

Checks:
  1. S3: every bucket exists and accepts write, read and delete.
  2. Presigned URL: the server signs a download link that works without keys
     (this is how devices will download models and datasets).
  3. MLflow: create a run, log a parameter, a metric and an artifact, and read the
     artifact back (artifact goes through the server to S3).
Prints a curl command to test the presigned link from a device.
"""

import os
import sys
import tempfile
import time
import urllib.request

import boto3
from botocore.config import Config

RESULTS = []


def env(name, default=""):
    return os.environ.get(name, default).strip()


def report(name, ok, detail=""):
    RESULTS.append(ok)
    mark = "OK  " if ok else "FAIL"
    print(f"[{mark}] {name}" + (f" -> {detail}" if detail else ""))


def s3_client(endpoint):
    return boto3.client(
        "s3",
        endpoint_url=endpoint or None,
        region_name=env("S3_REGION", "us-east-1"),
        aws_access_key_id=env("S3_ACCESS_KEY_ID"),
        aws_secret_access_key=env("S3_SECRET_ACCESS_KEY"),
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def check_buckets(s3, buckets):
    for bucket in buckets:
        key = f"infra-check/{int(time.time())}.txt"
        try:
            s3.put_object(Bucket=bucket, Key=key, Body=b"fedsbc")
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            s3.delete_object(Bucket=bucket, Key=key)
            report(f"S3 bucket {bucket}", body == b"fedsbc", "escritura, lectura y borrado")
        except Exception as err:  # show any S3 error to the user
            report(f"S3 bucket {bucket}", False, str(err))


def check_presigned(s3, bucket):
    key = "infra-check/hello.txt"
    try:
        s3.put_object(Bucket=bucket, Key=key, Body=b"hola desde fedsbc\n")
        url = s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key},
                                        ExpiresIn=600)
        with urllib.request.urlopen(url, timeout=10) as resp:
            ok = resp.read() == b"hola desde fedsbc\n"
        report("URL firmada (red interna)", ok)
    except Exception as err:
        report("URL firmada (red interna)", False, str(err))
    return key


def public_link(bucket, key):
    """Sign with the address the devices use. The signature includes the host."""
    endpoint = env("S3_PUBLIC_ENDPOINT_URL")
    if not endpoint and env("S3_ENDPOINT_URL"):
        endpoint = f"http://{env('HOST_IP')}:3900"
    public = s3_client(endpoint)
    return public.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key},
                                         ExpiresIn=3600)


def check_mlflow():
    import mlflow

    uri = env("MLFLOW_CHECK_URI", "http://mlflow:5000")
    mlflow.set_tracking_uri(uri)
    healthy = False
    for _ in range(30):  # the server may still be starting
        try:
            urllib.request.urlopen(uri + "/health", timeout=5)
            healthy = True
            break
        except Exception:
            time.sleep(2)
    if not healthy:
        report("MLflow responde en " + uri, False, "revisa: docker compose logs mlflow")
        return
    try:
        mlflow.set_experiment("infra-check")
        with mlflow.start_run(run_name="infra-check") as run:
            mlflow.log_param("check", "infra")
            mlflow.log_metric("value", 1.0)
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "hello.txt")
                with open(path, "w") as f:
                    f.write("fedsbc")
                mlflow.log_artifact(path)
        with tempfile.TemporaryDirectory() as tmp:
            local = mlflow.artifacts.download_artifacts(run_id=run.info.run_id,
                                                        artifact_path="hello.txt", dst_path=tmp)
            ok = open(local).read() == "fedsbc"
        report("MLflow: run, métrica y artefacto en S3", ok, f"run {run.info.run_id}")
    except Exception as err:
        report("MLflow: run, métrica y artefacto en S3", False, str(err))


def main():
    buckets = [b.strip() for b in env("S3_BUCKETS").split(",") if b.strip()]
    s3 = s3_client(env("S3_ENDPOINT_URL"))
    print("== Almacenamiento S3 ==")
    check_buckets(s3, buckets)
    datasets = next((b for b in buckets if "dataset" in b), buckets[0])
    key = check_presigned(s3, datasets)
    print("== MLflow ==")
    check_mlflow()

    print("\n== Prueba desde un dispositivo (válida 1 hora) ==")
    print("Ejecuta esto en una Pi; debe imprimir 'hola desde fedsbc':")
    print(f'curl -s "{public_link(datasets, key)}"')

    failed = RESULTS.count(False)
    print(f"\nResultado: {len(RESULTS) - failed}/{len(RESULTS)} pruebas OK")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
