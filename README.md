# iot-server-infra

Infraestructura del servidor de fedsbc, con Docker Compose (on-premise o en una VM en la nube).

| Servicio | Puerto | Para qué |
|---|---|---|
| `postgresql` | 5432 | Base de la plataforma (telemetría, FL) y base `mlflow` |
| `mosquitto` | 1883, 8883 | MQTT de los dispositivos |
| `zookeeper`, `kafka` | 2181, 9092 | Eventos internos |
| `garage` | 3900 (S3), 3903 (consola), solo IT | Almacenamiento de objetos con API S3: modelos, datasets, resultados, artefactos de MLflow |
| `garage-init` | — | Tarea única: crea los buckets y da acceso a la clave de la plataforma |
| `mlflow` | 5000, solo IT | Seguimiento de experimentos (metadatos en Postgres, artefactos en S3) |

Toda la configuración está en `.env` (plantilla: `.env.example`).

## Separación OT/IT

Los dispositivos solo hablan con el servidor: MQTT (8883, con certificado), Flower (9192) y la
pasarela de artefactos (8443, con certificado; está en `iot-server-background`). El
almacenamiento y MLflow son solo IT: se publican en `IT_BIND_IP` (127.0.0.1 en un servidor con
una sola interfaz). Los demás stacks del servidor se unen a la red interna `fedsbc` y usan los
nombres de servicio (`garage`, `mlflow`, `postgresql`).

## Instalación

```cmd
copy .env.example .env
docker run --rm -v "%cd%\scripts:/s" python:3.12-alpine python /s/gen_secrets.py
```

Pega las cuatro líneas que imprime el segundo comando en `.env`, revisa `HOST_IP` y levanta todo:

```cmd
docker compose up -d --build
docker compose run --rm mlflow check
```

`check` prueba los buckets y una corrida de MLflow con un artefacto. Con IDs de dispositivo
(`check NODE001 NODE003`) deja además un archivo de prueba por dispositivo para probar la
pasarela.

- Consola de MLflow: `http://localhost:5000`
- Consola de Garage: `http://localhost:3903` (contraseña: `GARAGE_ADMIN_TOKEN`)

## Buckets

| Bucket | Contenido |
|---|---|
| `fedsbc-models` | Versiones de modelos (`.tflite`, `.keras`) con su sha256 |
| `fedsbc-datasets` | Particiones de datasets públicos para los experimentos |
| `fedsbc-runs` | Actualizaciones por nodo y ronda, y exportaciones por corrida |
| `fedsbc-mlflow` | Artefactos de MLflow |

Los dispositivos no tienen claves S3 ni acceso al almacenamiento: descargan solo por la pasarela.

## Usar AWS S3 en lugar de Garage

La plataforma solo depende de la API S3. En `.env`: deja vacío `S3_ENDPOINT_URL`, pon la región y las claves de AWS en `S3_REGION`,
`S3_ACCESS_KEY_ID` y `S3_SECRET_ACCESS_KEY`, crea los buckets en AWS y quita los servicios
`garage` y `garage-init` del compose (y la dependencia de `mlflow` hacia `garage-init`).

## Certificados (PKI)

`pki/pki.py` crea la CA de la plataforma, emite todos los certificados y copia cada uno al
repo donde se usa. En git solo está el script: los certificados y claves están en
`.gitignore`. Configuración en `.env` (`PKI_*`).

```
python pki/run.py bootstrap   # CAs, Mosquitto, pasarela, web, servicios y certificado de inscripción
python pki/run.py status      # qué hay, de quién, emisor y vencimiento
python pki/run.py finish      # fin de la transición: se deja de aceptar la CA anterior
```

Funciona igual en Windows y Linux. Si no está instalado el paquete `cryptography`, el script
se ejecuta dentro de un contenedor (solo hace falta Docker).

**Inscripción automática de dispositivos:** todas las SBC llevan el mismo certificado de
inscripción (`claim-crt.pem`). Al instalarse, cada una crea su clave privada y pide a la
pasarela su propio certificado (CN = ID). Solo funciona si el ID está registrado en `DEVICES`
y su inscripción está abierta (`ENROLLMENT_OPEN`, abierta por defecto; se cierra al emitir).
Para reinstalar un equipo:
`UPDATE DEVICES SET ENROLLMENT_OPEN = TRUE WHERE ID_DEVICE = 'NODE001';`

| Destino | Archivos |
|---|---|
| `iot-server-infra/certs` (Mosquitto) | `ca-crt.pem`, `server-crt.pem`, `server-key.pem` |
| `iot-server-background/certs` | `ca-crt.pem`, `client-crt.pem`, `client-key.pem` (MQTT de los servicios); `gateway-crt.pem`, `gateway-key.pem`, `fedsbc-ca.pem`, `issuing-ca-crt.pem`, `issuing-ca-key.pem` (pasarela) |
| `iot-server-web-app/certs` (nginx) | `ca-crt.pem`, `server-crt.pem`, `server-key.pem` |
| `iot-device-background/certs` | `ca-crt.pem`, `claim-crt.pem`, `claim-key.pem` (iguales para todas las SBC) |

Antes de sobrescribir una carpeta `certs/`, la primera vez se guarda una copia
`certs.bak-<fecha>`. `bootstrap` es idempotente: conserva los certificados vigentes.

**`pki/ca/ca-key.pem` es la llave de toda la plataforma: guárdala fuera del repo y con
respaldo.**

## Migraciones de Postgres

Los scripts de `postgresql/` se ejecutan solos solo cuando el volumen es nuevo. En una base
existente, aplica cada script nuevo a mano:

```cmd
docker compose exec -T postgresql psql -U postgres-sbc-pms -d db_sbc_pms < postgresql\00N_nombre.sql
```
