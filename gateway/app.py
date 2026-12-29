"""Gateway de obra: recibe las fotos de las cámaras y las sube a S3.

Endpoints:
  POST /foto    -> formulario multipart con 'imagen' (jpg/png) y 'zona'
  GET  /health  -> liveness probe (el proceso está vivo)
  GET  /ready   -> readiness probe (puede llegar al bucket de S3)
"""
import logging
import os
import re
import socket
from datetime import datetime, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from flask import Flask, jsonify, request

BUCKET = os.environ.get("BUCKET", "")
REGION = os.environ.get("AWS_REGION", "us-east-1")
MODO_PRUEBA = os.environ.get("MODO_PRUEBA", "0") == "1"
ZONAS = [z.strip() for z in os.environ.get("ZONAS", "").split(",") if z.strip()]
MAX_MB = int(os.environ.get("MAX_MB", "10"))

TIPOS = {"image/jpeg": "jpg", "image/png": "png"}
ZONA_VALIDA = re.compile(r"^[a-z0-9-]{1,40}$")
POD = socket.gethostname()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("gateway")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_MB * 1024 * 1024

s3 = None if MODO_PRUEBA else boto3.client("s3", region_name=REGION)


def error(msg, codigo):
    log.warning("Rechazada (%s): %s", codigo, msg)
    return jsonify(ok=False, error=msg, pod=POD), codigo


@app.get("/health")
def health():
    return jsonify(estado="ok", pod=POD)


@app.get("/ready")
def ready():
    if MODO_PRUEBA:
        return jsonify(estado="ok", modo="prueba", pod=POD)
    try:
        s3.head_bucket(Bucket=BUCKET)
        return jsonify(estado="ok", pod=POD)
    except (ClientError, BotoCoreError) as e:
        log.error("No se puede acceder al bucket %s: %s", BUCKET, e)
        return jsonify(estado="sin acceso a S3", pod=POD), 503


@app.post("/foto")
def foto():
    zona = request.form.get("zona", "").strip().lower()
    imagen = request.files.get("imagen")

    if not zona or imagen is None:
        return error("Faltan los campos 'zona' o 'imagen'", 400)
    if not ZONA_VALIDA.match(zona):
        return error("Nombre de zona no válido", 400)
    if ZONAS and zona not in ZONAS:
        return error(f"Zona desconocida: {zona}", 400)
    extension = TIPOS.get(imagen.mimetype)
    if extension is None:
        return error("Solo se aceptan imágenes JPG o PNG", 415)

    datos = imagen.read()
    if not datos:
        return error("La imagen está vacía", 400)

    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S-%fZ")
    clave = f"fotos/{zona}/{fecha}.{extension}"

    if MODO_PRUEBA:
        log.info("[MODO PRUEBA] Se subiría %s (%d bytes)", clave, len(datos))
    else:
        try:
            s3.put_object(
                Bucket=BUCKET,
                Key=clave,
                Body=datos,
                ContentType=imagen.mimetype,
                Metadata={"zona": zona, "pod": POD},
            )
        except (ClientError, BotoCoreError) as e:
            log.error("Error subiendo %s: %s", clave, e)
            return error("No se pudo guardar la foto en S3", 502)
        log.info("Subida s3://%s/%s (%d bytes)", BUCKET, clave, len(datos))

    return jsonify(ok=True, clave=clave, pod=POD), 201


@app.errorhandler(413)
def demasiado_grande(_):
    return error(f"La imagen supera {MAX_MB} MB", 413)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
