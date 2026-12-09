"""Print new random secrets for the Garage settings in .env.

Windows (cmd), from the iot-server-infra folder:
    docker run --rm -v "%cd%\\scripts:/s" python:3.12-alpine python /s/gen_secrets.py
Linux:
    docker run --rm -v "$PWD/scripts:/s" python:3.12-alpine python /s/gen_secrets.py

Copy the output lines into .env (replace the empty values).
"""

import base64
import secrets

print(f"GARAGE_RPC_SECRET={secrets.token_hex(32)}")
print(f"GARAGE_ADMIN_TOKEN={base64.b64encode(secrets.token_bytes(32)).decode()}")
print(f"S3_ACCESS_KEY_ID=GK{secrets.token_hex(12)}")
print(f"S3_SECRET_ACCESS_KEY={secrets.token_hex(32)}")
