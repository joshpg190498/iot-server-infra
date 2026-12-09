"""Create the fedsbc buckets in Garage and give the platform key access to them.

Runs once after Garage starts (service garage-init). Safe to run again: existing
buckets are kept and permissions are only added. Uses the Garage admin API v2 and
only the Python standard library.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ADMIN_URL = os.environ.get("GARAGE_ADMIN_URL", "http://garage:3903").rstrip("/")
TOKEN = os.environ.get("GARAGE_ADMIN_TOKEN", "")
KEY_ID = os.environ.get("S3_ACCESS_KEY_ID", "")
BUCKETS = [b.strip() for b in os.environ.get("S3_BUCKETS", "").split(",") if b.strip()]
WAIT_S = int(os.environ.get("GARAGE_WAIT_S", "90"))


def call(method, path, body=None):
    """Call the admin API. Returns (status, parsed json or text)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(ADMIN_URL + path, data=data, method=method)
    req.add_header("Authorization", f"Bearer {TOKEN}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode()
            status = resp.status
    except urllib.error.HTTPError as err:
        raw = err.read().decode()
        status = err.code
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw


def wait_for_garage():
    """Wait until the admin API answers and the default key exists."""
    deadline = time.time() + WAIT_S
    last = ""
    while time.time() < deadline:
        try:
            status, body = call("GET", "/v2/GetKeyInfo?id=" + urllib.parse.quote(KEY_ID))
            if status == 200:
                return
            last = f"HTTP {status}: {body}"
        except OSError as err:  # connection refused while Garage starts
            last = str(err)
        time.sleep(2)
    fail(f"Garage no respondió o la clave {KEY_ID} no existe tras {WAIT_S} s. Último error: {last}")


def bucket_id(name):
    status, body = call("GET", "/v2/GetBucketInfo?globalAlias=" + urllib.parse.quote(name))
    if status == 200:
        return body["id"], False
    status, body = call("POST", "/v2/CreateBucket", {"globalAlias": name})
    if status != 200:
        fail(f"No se pudo crear el bucket {name}: HTTP {status}: {body}")
    return body["id"], True


def allow(bid, name):
    perms = {"read": True, "write": True, "owner": True}
    status, body = call("POST", "/v2/AllowBucketKey",
                        {"bucketId": bid, "accessKeyId": KEY_ID, "permissions": perms})
    if status != 200:
        fail(f"No se pudo dar acceso al bucket {name}: HTTP {status}: {body}")


def fail(msg):
    print(f"[garage-init] ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    if not TOKEN or not KEY_ID or not BUCKETS:
        fail("Faltan GARAGE_ADMIN_TOKEN, S3_ACCESS_KEY_ID o S3_BUCKETS en el .env")
    wait_for_garage()
    for name in BUCKETS:
        bid, created = bucket_id(name)
        allow(bid, name)
        print(f"[garage-init] bucket {name}: {'creado' if created else 'ya existía'}, acceso OK")
    print("[garage-init] listo")


if __name__ == "__main__":
    main()
