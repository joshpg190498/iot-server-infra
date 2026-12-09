# iot-server-infra

Infraestructura del servidor de fedsbc, con Docker Compose (on-premise o en una VM en la nube).

| Servicio | Puerto | Para qué |
|---|---|---|
| `postgresql` | 5432 | Base de la plataforma (telemetría, FL) y base `mlflow` |
| `mosquitto` | 1883, 8883 | MQTT de los dispositivos |
| `zookeeper`, `kafka` | 2181, 9092 | Eventos internos |
| `garage` | 3900 (S3), 3903 (consola) | Almacenamiento de objetos con API S3: modelos, datasets, resultados, artefactos de MLflow |
| `garage-init` | — | Tarea única: crea los buckets y da acceso a la clave de la plataforma |
| `mlflow` | 5000 | Seguimiento de experimentos (metadatos en Postgres, artefactos en S3) |

Toda la configuración está en `.env` (plantilla: `.env.example`).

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

`check` prueba los buckets, una URL firmada y una corrida de MLflow con un artefacto, e
imprime un `curl` para probar la descarga desde un dispositivo.

- Consola de MLflow: `http://localhost:5000`
- Consola de Garage: `http://localhost:3903` (contraseña: `GARAGE_ADMIN_TOKEN`)

## Buckets

| Bucket | Contenido |
|---|---|
| `fedsbc-models` | Versiones de modelos (`.tflite`, `.keras`) con su sha256 |
| `fedsbc-datasets` | Particiones de datasets públicos para los experimentos |
| `fedsbc-runs` | Actualizaciones por nodo y ronda, y exportaciones por corrida |
| `fedsbc-mlflow` | Artefactos de MLflow |

Los dispositivos no tienen claves S3: descargan con URLs firmadas que genera el servidor.

## Usar AWS S3 en lugar de Garage

La plataforma solo depende de la API S3. En `.env`: deja vacíos `S3_ENDPOINT_URL` y
`S3_PUBLIC_ENDPOINT_URL`, pon la región y las claves de AWS en `S3_REGION`,
`S3_ACCESS_KEY_ID` y `S3_SECRET_ACCESS_KEY`, crea los buckets en AWS y quita los servicios
`garage` y `garage-init` del compose (y la dependencia de `mlflow` hacia `garage-init`).

## Migraciones de Postgres

Los scripts de `postgresql/` se ejecutan solos solo cuando el volumen es nuevo. En una base
existente, aplica cada script nuevo a mano:

```cmd
docker compose exec -T postgresql psql -U postgres-sbc-pms -d db_sbc_pms < postgresql\00N_nombre.sql
```
