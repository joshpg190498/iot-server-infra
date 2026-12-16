"""fedsbc PKI: creates the platform CAs, issues the server certificates and the device
claim certificate, and copies each one to the folder where it is used. Certificates and keys are never stored in git:
only this script is. Run it through the launcher: python pki/run.py <command>.

    pki bootstrap         first time: CAs, server certificates and the claim certificate,
                          copied to the repos (idempotent: valid certificates are kept)
    pki device NODE005    only in per-device mode: one more device, issued by hand
    pki status            what exists, for whom, issuer and expiry
    pki finish            end of transition: stop trusting the old CA

Settings come from iot-server-infra/.env:
    HOST_IP, PKI_SERVER_IPS (all server IPs devices may use: LAN, VPN...), PKI_SERVER_DNS, PKI_DEVICE_MODE, PKI_SHARED_CN, PKI_DEVICES,
    PKI_DEVICE_CERTS, PKI_BACKGROUND_CERTS, PKI_WEB_CERTS, PKI_DAYS

Device mode (PKI_DEVICE_MODE):
    enroll      (default) one shared CLAIM certificate (CN = PKI_CLAIM_CN) goes to every
                device (iot-device-background/certs). On install, the device creates its
                own key and asks the artifact gateway for its own certificate
                (CN = device ID), signed by the issuing CA. The claim certificate can only
                enroll a registered device whose enrollment is open.
    per-device  certificates issued by hand with `pki device <ID>` (pki/out/devices/).

CAs: the root CA (pki/ca, keep its key offline) signs the server certificates, the claim
certificate and the issuing CA. The issuing CA key goes to the gateway, which signs
device certificates; the root key never leaves pki/ca.

Where each certificate goes:
    iot-server-infra/certs        Mosquitto: ca-crt.pem, server-crt.pem, server-key.pem
    iot-server-background/certs   services: ca-crt.pem, client-crt.pem, client-key.pem (MQTT)
                                  gateway: gateway-crt.pem, gateway-key.pem, fedsbc-ca.pem,
                                  issuing-ca-crt.pem, issuing-ca-key.pem
    iot-server-web-app/certs      nginx: ca-crt.pem, server-crt.pem, server-key.pem
    iot-device-background/certs   enroll mode: ca-crt.pem, claim-crt.pem, claim-key.pem
    pki/out/devices/<ID>/         per-device mode

Transition: if Mosquitto trusted another CA before (the old certificates), bootstrap
keeps that CA in the Mosquitto and services bundle, so devices with old certificates
keep working. The gateway trusts only the new CA. After all devices have their new
certificate, `pki finish` removes the old CA and old certificates stop working.
"""

import argparse
import datetime as dt
import ipaddress
import os
import re
import shutil
import sys
import tarfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

PKI_DIR = os.path.dirname(os.path.abspath(__file__))
INFRA_DIR = os.path.dirname(PKI_DIR)
CA_DIR = os.path.join(PKI_DIR, "ca")
OUT_DIR = os.path.join(PKI_DIR, "out")
DEV_DIR = os.path.join(OUT_DIR, "devices")
CA_CRT, CA_KEY = os.path.join(CA_DIR, "ca-crt.pem"), os.path.join(CA_DIR, "ca-key.pem")
OLD_CA = os.path.join(CA_DIR, "old-ca-crt.pem")   # kept only during the transition
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
RENEW_DAYS = 30                                    # re-issue when less than this is left


# ---------------------------------------------------------------- settings
def read_env():
    values = {}
    path = os.path.join(INFRA_DIR, ".env")
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    values[k.strip()] = v.strip().strip('"').strip("'")
    values.update({k: v for k, v in os.environ.items() if k.startswith("PKI_")})
    return values


def split(value):
    return [x.strip() for x in (value or "").split(",") if x.strip()]


class Settings:
    def __init__(self):
        env = read_env()
        self.ips = split(env.get("PKI_SERVER_IPS")) or split(env.get("HOST_IP"))
        self.dns = split(env.get("PKI_SERVER_DNS", "localhost"))
        self.devices = split(env.get("PKI_DEVICES"))
        self.mode = env.get("PKI_DEVICE_MODE", "enroll").strip().lower()
        if self.mode not in ("enroll", "per-device"):
            sys.exit("PKI_DEVICE_MODE debe ser 'enroll' o 'per-device'")
        self.claim_cn = env.get("PKI_CLAIM_CN", "fleet")
        self.device_certs = os.path.normpath(os.path.join(
            INFRA_DIR, env.get("PKI_DEVICE_CERTS", "../iot-device-background/certs")))
        self.days = int(env.get("PKI_DAYS", "3650"))
        self.background = os.path.normpath(os.path.join(
            INFRA_DIR, env.get("PKI_BACKGROUND_CERTS", "../iot-server-background/certs")))
        self.web = os.path.normpath(os.path.join(
            INFRA_DIR, env.get("PKI_WEB_CERTS", "../iot-server-web-app/certs")))
        self.infra = os.path.join(INFRA_DIR, "certs")


# ---------------------------------------------------------------- CA
def pem(crt):
    return crt.public_bytes(serialization.Encoding.PEM)


def key_pem(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


def write_file(path, data, private=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    if private:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass  # Windows mounts ignore permissions


def ensure_ca(days):
    if os.path.exists(CA_CRT) and os.path.exists(CA_KEY):
        with open(CA_CRT, "rb") as f:
            crt = x509.load_pem_x509_certificate(f.read())
        with open(CA_KEY, "rb") as f:
            key = serialization.load_pem_private_key(f.read(), password=None)
        if crt.public_key().public_numbers() != key.public_key().public_numbers():
            sys.exit("pki/ca/ca-key.pem no corresponde a pki/ca/ca-crt.pem")
        if crt.extensions.get_extension_for_class(x509.BasicConstraints).value.path_length == 0:
            sys.exit("La CA en pki/ca es de una versión anterior del script (no admite CA emisora).\n"
                     "Ningún equipo la usa todavía: borra la carpeta pki/ca y vuelve a ejecutar bootstrap.")
        return crt, key
    key = ec.generate_private_key(ec.SECP384R1())
    name = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "fedsbc"),
                      x509.NameAttribute(NameOID.COMMON_NAME, "fedsbc-ca")])
    now = dt.datetime.now(dt.timezone.utc)
    crt = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
           .public_key(key.public_key()).serial_number(x509.random_serial_number())
           .not_valid_before(now - dt.timedelta(minutes=5))
           .not_valid_after(now + dt.timedelta(days=max(days, 3650)))
           .add_extension(x509.BasicConstraints(ca=True, path_length=1), critical=True)
           .add_extension(x509.KeyUsage(digital_signature=False, key_encipherment=False,
                                        content_commitment=False, data_encipherment=False,
                                        key_agreement=False, key_cert_sign=True, crl_sign=True,
                                        encipher_only=False, decipher_only=False), critical=True)
           .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
           .sign(key, hashes.SHA384()))
    write_file(CA_CRT, pem(crt))
    write_file(CA_KEY, key_pem(key), private=True)
    print(f"[pki] CA nueva creada en {CA_DIR}. GUARDA ca-key.pem FUERA DEL REPO, CON RESPALDO.")
    return crt, key


# ---------------------------------------------------------------- certificates
def san_set(ips=(), dns=()):
    return {("ip", str(ipaddress.ip_address(i))) for i in ips} | {("dns", d.lower()) for d in dns}


def cert_sans(crt):
    try:
        ext = crt.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return set()
    return ({("ip", str(i)) for i in ext.get_values_for_type(x509.IPAddress)}
            | {("dns", d.lower()) for d in ext.get_values_for_type(x509.DNSName)})


def needs_issue(crt_path, ca_crt, want_sans=None):
    """True if missing, not signed by our CA, close to expiry or (server
    certificates) its addresses differ from PKI_SERVER_IPS / PKI_SERVER_DNS."""
    if not os.path.exists(crt_path):
        return True
    with open(crt_path, "rb") as f:
        crt = x509.load_pem_x509_certificate(f.read())
    left = crt.not_valid_after_utc - dt.datetime.now(dt.timezone.utc)
    if crt.issuer != ca_crt.subject or left < dt.timedelta(days=RENEW_DAYS):
        return True
    if want_sans is not None and cert_sans(crt) != want_sans:
        print(f"[pki] {os.path.basename(crt_path)}: cambiaron las direcciones del servidor, se emite de nuevo")
        return True
    return False


def issue(cn, server, ca_crt, ca_key, days, ips=(), dns=()):
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.timezone.utc)
    usage = ExtendedKeyUsageOID.SERVER_AUTH if server else ExtendedKeyUsageOID.CLIENT_AUTH
    b = (x509.CertificateBuilder()
         .subject_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "fedsbc"),
                                  x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
         .issuer_name(ca_crt.subject).public_key(key.public_key())
         .serial_number(x509.random_serial_number())
         .not_valid_before(now - dt.timedelta(minutes=5))
         # never beyond the CA expiry
         .not_valid_after(min(now + dt.timedelta(days=days), ca_crt.not_valid_after_utc))
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
         .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=False,
                                      content_commitment=False, data_encipherment=False,
                                      key_agreement=True, key_cert_sign=False, crl_sign=False,
                                      encipher_only=False, decipher_only=False), critical=True)
         .add_extension(x509.ExtendedKeyUsage([usage]), critical=False))
    sans = [x509.IPAddress(ipaddress.ip_address(i)) for i in ips] + [x509.DNSName(d) for d in dns]
    if sans:
        b = b.add_extension(x509.SubjectAlternativeName(sans), critical=False)
    return b.sign(ca_key, hashes.SHA256()), key


def ensure_cert(name, server, ca_crt, ca_key, s, dns_extra=()):
    folder = os.path.join(OUT_DIR, name)
    crt_path = os.path.join(folder, f"{name}-crt.pem")
    ips = s.ips if server else ()
    dns = list(s.dns) + list(dns_extra) if server else ()
    if needs_issue(crt_path, ca_crt, san_set(ips, dns) if server else None):
        if server and not ips and not dns:
            sys.exit("Define HOST_IP o PKI_SERVER_IPS en .env (IP por la que llegan los dispositivos)")
        crt, key = issue(name, server, ca_crt, ca_key, s.days, ips, dns)
        write_file(crt_path, pem(crt))
        write_file(os.path.join(folder, f"{name}-key.pem"), key_pem(key), private=True)
        print(f"[pki] emitido {name} ({'servidor' if server else 'cliente'})")
    else:
        print(f"[pki] {name} vigente, se conserva")
    return crt_path, os.path.join(folder, f"{name}-key.pem")


def ensure_issuing_ca(ca_crt, ca_key, days):
    """Intermediate CA used by the gateway to sign device certificates."""
    folder = os.path.join(OUT_DIR, "issuing-ca")
    crt_path, key_path = os.path.join(folder, "issuing-ca-crt.pem"), os.path.join(folder, "issuing-ca-key.pem")
    if not needs_issue(crt_path, ca_crt):
        print("[pki] issuing-ca vigente, se conserva")
        return crt_path, key_path
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.timezone.utc)
    crt = (x509.CertificateBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "fedsbc"),
                                    x509.NameAttribute(NameOID.COMMON_NAME, "fedsbc-devices-ca")]))
           .issuer_name(ca_crt.subject).public_key(key.public_key())
           .serial_number(x509.random_serial_number())
           .not_valid_before(now - dt.timedelta(minutes=5))
           .not_valid_after(min(now + dt.timedelta(days=days), ca_crt.not_valid_after_utc))
           .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
           .add_extension(x509.KeyUsage(digital_signature=False, key_encipherment=False,
                                        content_commitment=False, data_encipherment=False,
                                        key_agreement=False, key_cert_sign=True, crl_sign=True,
                                        encipher_only=False, decipher_only=False), critical=True)
           .sign(ca_key, hashes.SHA384()))
    write_file(crt_path, pem(crt))
    write_file(key_path, key_pem(key), private=True)
    print("[pki] emitido issuing-ca (CA emisora de dispositivos)")
    return crt_path, key_path


# ---------------------------------------------------------------- distribution
def backup_once(folder):
    """Copy an existing certs folder aside before the first overwrite."""
    marker = os.path.join(folder, ".fedsbc-pki")
    if os.path.isdir(folder) and not os.path.exists(marker) and os.listdir(folder):
        dest = folder + ".bak-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copytree(folder, dest)
        print(f"[pki] respaldo de {folder} en {dest}")
    os.makedirs(folder, exist_ok=True)
    write_file(marker, b"managed by iot-server-infra/pki/pki.py\n")


def copy(src, dst, private=False):
    with open(src, "rb") as f:
        write_file(dst, f.read(), private)


def capture_old_ca(s, ca_crt):
    """First run only: remember the CA Mosquitto trusted before (transition)."""
    current = os.path.join(s.infra, "ca-crt.pem")
    if os.path.exists(OLD_CA) or not os.path.exists(current):
        return
    with open(current, "rb") as f:
        certs = x509.load_pem_x509_certificates(f.read())
    old = [c for c in certs if c.subject != ca_crt.subject]
    if old:
        write_file(OLD_CA, b"".join(pem(c) for c in old))
        print("[pki] transición: Mosquitto seguirá aceptando la CA anterior hasta `pki finish`")


def trust_bundle():
    with open(CA_CRT, "rb") as f:
        data = f.read()
    if os.path.exists(OLD_CA):
        with open(OLD_CA, "rb") as f:
            data += f.read()
    return data


def export_device(dev, ca_crt, ca_key, s):
    crt, key = ensure_cert(dev, False, ca_crt, ca_key, s)
    folder = os.path.join(DEV_DIR, dev)
    copy(CA_CRT, os.path.join(folder, "ca-crt.pem"))
    copy(crt, os.path.join(folder, "client-crt.pem"))
    copy(key, os.path.join(folder, "client-key.pem"), private=True)
    with tarfile.open(os.path.join(DEV_DIR, f"{dev}.tar.gz"), "w:gz") as tar:
        for name in ("ca-crt.pem", "client-crt.pem", "client-key.pem"):
            tar.add(os.path.join(folder, name), arcname=name)


def distribute(s, ca_crt, ca_key):
    bundle = trust_bundle()
    mosq = ensure_cert("mosquitto", True, ca_crt, ca_key, s, dns_extra=["mosquitto"])
    gw = ensure_cert("gateway", True, ca_crt, ca_key, s, dns_extra=["artifact-gateway"])
    web = ensure_cert("web", True, ca_crt, ca_key, s)
    svc = ensure_cert("svc-background", False, ca_crt, ca_key, s)

    backup_once(s.infra)
    write_file(os.path.join(s.infra, "ca-crt.pem"), bundle)
    copy(mosq[0], os.path.join(s.infra, "server-crt.pem"))
    copy(mosq[1], os.path.join(s.infra, "server-key.pem"), private=True)

    if os.path.isdir(os.path.dirname(s.background)):
        backup_once(s.background)
        write_file(os.path.join(s.background, "ca-crt.pem"), bundle)
        copy(CA_CRT, os.path.join(s.background, "fedsbc-ca.pem"))
        copy(svc[0], os.path.join(s.background, "client-crt.pem"))
        copy(svc[1], os.path.join(s.background, "client-key.pem"), private=True)
        copy(gw[0], os.path.join(s.background, "gateway-crt.pem"))
        copy(gw[1], os.path.join(s.background, "gateway-key.pem"), private=True)
        if s.mode == "enroll":
            issuing = ensure_issuing_ca(ca_crt, ca_key, s.days)
            copy(issuing[0], os.path.join(s.background, "issuing-ca-crt.pem"))
            copy(issuing[1], os.path.join(s.background, "issuing-ca-key.pem"), private=True)
    else:
        print(f"[pki] AVISO: no existe {os.path.dirname(s.background)}; se omite background")

    if os.path.isdir(os.path.dirname(s.web)):
        backup_once(s.web)
        copy(CA_CRT, os.path.join(s.web, "ca-crt.pem"))
        copy(web[0], os.path.join(s.web, "server-crt.pem"))
        copy(web[1], os.path.join(s.web, "server-key.pem"), private=True)
    else:
        print(f"[pki] AVISO: no existe {os.path.dirname(s.web)}; se omite la web")

    if s.mode == "enroll":
        claim = ensure_cert(s.claim_cn, False, ca_crt, ca_key, s)
        if os.path.isdir(os.path.dirname(s.device_certs)):
            backup_once(s.device_certs)
            # the old shared client certificate must not be installed again
            for old in ("client-crt.pem", "client-key.pem"):
                if os.path.exists(os.path.join(s.device_certs, old)):
                    os.remove(os.path.join(s.device_certs, old))
            copy(CA_CRT, os.path.join(s.device_certs, "ca-crt.pem"))
            copy(claim[0], os.path.join(s.device_certs, "claim-crt.pem"))
            copy(claim[1], os.path.join(s.device_certs, "claim-key.pem"), private=True)
            print(f"[pki] certificado de inscripción copiado a {s.device_certs}")
        else:
            print(f"[pki] AVISO: no existe {os.path.dirname(s.device_certs)}; los archivos están en pki/out/{s.claim_cn}")
    else:
        for dev in s.devices:
            export_device(dev, ca_crt, ca_key, s)


# ---------------------------------------------------------------- commands
def cmd_bootstrap(_args):
    s = Settings()
    if s.mode == "per-device" and not s.devices:
        print("[pki] AVISO: PKI_DEVICES está vacío en .env; no se emiten certificados de dispositivo")
    ca_crt, ca_key = ensure_ca(s.days)
    capture_old_ca(s, ca_crt)
    distribute(s, ca_crt, ca_key)
    if s.mode == "enroll":
        print("[pki] listo. Reinicia Mosquitto y los servicios; copia iot-device-background/certs a cada dispositivo.")
    else:
        print("[pki] listo. Reinicia Mosquitto y los servicios; copia pki/out/devices/<ID>.tar.gz a cada dispositivo.")


def cmd_device(args):
    if not NAME_RE.match(args.id):
        sys.exit(f"ID de dispositivo inválido: {args.id!r}")
    s = Settings()
    if s.mode == "enroll":
        sys.exit("Con PKI_DEVICE_MODE=enroll cada dispositivo pide su certificado al instalarse: no hace falta emitirlo a mano.")
    ca_crt, ca_key = ensure_ca(s.days)
    export_device(args.id, ca_crt, ca_key, s)
    if args.id not in s.devices:
        print(f"[pki] recuerda agregar {args.id} a PKI_DEVICES en .env")
    print(f"[pki] copia pki/out/devices/{args.id}.tar.gz al dispositivo")


def cmd_finish(_args):
    if not os.path.exists(OLD_CA):
        print("[pki] no hay transición en curso")
        return
    os.remove(OLD_CA)
    s = Settings()
    write_file(os.path.join(s.infra, "ca-crt.pem"), trust_bundle())
    if os.path.isdir(s.background):
        write_file(os.path.join(s.background, "ca-crt.pem"), trust_bundle())
    print("[pki] CA anterior retirada. Reinicia Mosquitto y los servicios: los certificados viejos dejan de funcionar.")


def describe(path, ca_subject):
    try:
        with open(path, "rb") as f:
            certs = x509.load_pem_x509_certificates(f.read())
    except (OSError, ValueError):
        return
    for c in certs:
        cn = c.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        who = cn[0].value if cn else c.subject.rfc4514_string()
        ca = "CA nueva" if c.issuer == ca_subject else "OTRA CA"
        print(f"  {os.path.relpath(path, os.path.dirname(INFRA_DIR)):<60} {who:<16} {ca:<9} vence {c.not_valid_after_utc.date()}")


def cmd_status(_args):
    s = Settings()
    if not os.path.exists(CA_CRT):
        print("[pki] aún no hay CA: ejecuta `pki bootstrap`")
        return
    with open(CA_CRT, "rb") as f:
        ca_subject = x509.load_pem_x509_certificate(f.read()).subject
    print("transición en curso (Mosquitto acepta la CA anterior)" if os.path.exists(OLD_CA)
          else "sin transición")
    print(f"modo de dispositivos: {s.mode}")
    for folder in (s.infra, s.background, s.web, s.device_certs):
        for name in ("ca-crt.pem", "server-crt.pem", "client-crt.pem", "gateway-crt.pem", "fedsbc-ca.pem",
                     "issuing-ca-crt.pem", "claim-crt.pem"):
            describe(os.path.join(folder, name), ca_subject)
    for dev in sorted(os.listdir(DEV_DIR)) if os.path.isdir(DEV_DIR) else []:
        describe(os.path.join(DEV_DIR, dev, "client-crt.pem"), ca_subject)


def main():
    p = argparse.ArgumentParser(description="PKI de fedsbc")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bootstrap").set_defaults(func=cmd_bootstrap)
    d = sub.add_parser("device")
    d.add_argument("id")
    d.set_defaults(func=cmd_device)
    sub.add_parser("status").set_defaults(func=cmd_status)
    sub.add_parser("finish").set_defaults(func=cmd_finish)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
