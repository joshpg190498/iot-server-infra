"""Cross-platform launcher for the fedsbc PKI (Windows, Linux, macOS).

    python pki/run.py bootstrap
    python pki/run.py status
    python pki/run.py finish

Run it from the iot-server-infra folder. If the Python package `cryptography` is
installed, pki.py runs directly. Otherwise it runs inside a python:3.12-alpine
container (only Docker is needed). The parent folder, with all the repos, is
mounted so each certificate can be copied to the repo that uses it.
Only the standard library is used here.
"""

import os
import shutil
import subprocess
import sys

PKI_DIR = os.path.dirname(os.path.abspath(__file__))
INFRA_DIR = os.path.dirname(PKI_DIR)
PARENT_DIR = os.path.dirname(INFRA_DIR)
IMAGE = os.environ.get("PKI_PYTHON_IMAGE", "python:3.12-alpine")


def has_cryptography():
    try:
        import cryptography  # noqa: F401
        return True
    except ImportError:
        return False


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2

    if has_cryptography() and os.environ.get("PKI_USE_DOCKER") != "1":
        return subprocess.call([sys.executable, os.path.join(PKI_DIR, "pki.py"), *args], cwd=INFRA_DIR)

    if shutil.which("docker") is None:
        print("Hace falta Docker, o el paquete de Python 'cryptography' (pip install cryptography).",
              file=sys.stderr)
        return 1
    name = os.path.basename(INFRA_DIR)
    inner = ("pip install -q --disable-pip-version-check --root-user-action=ignore cryptography"
             " && python pki/pki.py " + " ".join(args))
    cmd = ["docker", "run", "--rm", "-v", f"{PARENT_DIR}:/work", "-w", f"/work/{name}", IMAGE, "sh", "-c", inner]
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
