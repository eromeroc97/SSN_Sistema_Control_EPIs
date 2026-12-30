"""Lambda evaluar_epis (Bloque B · Detección de EPIs).

Se dispara cuando se sube una foto a S3 en `fotos/{zona}/{fecha}.{jpg|png}`:
  1. Lee los EPIs obligatorios de la zona en DynamoDB (`epis-normativas`).
  2. Envía la imagen a Amazon Rekognition (`DetectProtectiveEquipment`).
  3. Evalúa si cada persona cumple la normativa de la zona.
  4. Guarda la inspección en DynamoDB (`epis-inspecciones`).
  5. Si hay incumplimiento (`cumplen < personas`), publica una alerta en SNS.
"""
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote_plus

log = logging.getLogger("evaluar_epis")
log.setLevel(logging.INFO)

REGION = os.environ.get("AWS_REGION", "us-east-1")
TABLA_NORMATIVAS = os.environ.get("TABLA_NORMATIVAS", "epis-normativas")
TABLA_INSPECCIONES = os.environ.get("TABLA_INSPECCIONES", "epis-inspecciones")
TOPIC_ALERTAS_ARN = os.environ.get("TOPIC_ALERTAS_ARN", "")
MIN_CONFIDENCE = float(os.environ.get("MIN_CONFIDENCE", "80"))

EPIS_VALIDOS = ("HEAD_COVER", "FACE_COVER", "HAND_COVER")

NOMBRES_EPI = {
    "HEAD_COVER": "casco (HEAD_COVER)",
    "FACE_COVER": "mascarilla (FACE_COVER)",
    "HAND_COVER": "guantes (HAND_COVER)",
}

# Formato generado por el gateway: 2026-12-29T12-50-48-453756Z.jpg
PATRON_FECHA_CLAVE = re.compile(
    r"(\d{4}-\d{2}-\d{2})T(\d{2})-(\d{2})-(\d{2})(?:-\d+)?Z"
)

# Clientes AWS inicializados de forma perezosa (permite importar el módulo en tests sin credenciales)
_rekognition = None
_dynamodb = None
_sns = None


def _get_clients():
    global _rekognition, _dynamodb, _sns
    if _rekognition is None or _dynamodb is None or _sns is None:
        import boto3

        if _rekognition is None:
            _rekognition = boto3.client("rekognition", region_name=REGION)
        if _dynamodb is None:
            _dynamodb = boto3.resource("dynamodb", region_name=REGION)
        if _sns is None:
            _sns = boto3.client("sns", region_name=REGION)
    return _rekognition, _dynamodb, _sns


def extraer_zona(clave: str) -> str | None:
    """Extrae la zona de una clave S3 `fotos/{zona}/{archivo}`."""
    partes = clave.split("/")
    if len(partes) < 3 or partes[0] != "fotos" or not partes[1]:
        return None
    return partes[1]


def extraer_fecha_iso(clave: str, event_time: str | None = None) -> str:
    """Obtiene la fecha ISO 8601 (`YYYY-MM-DDTHH:MM:SSZ`) desde la clave o el evento."""
    nombre_archivo = clave.rsplit("/", 1)[-1]
    match = PATRON_FECHA_CLAVE.search(nombre_archivo)
    if match:
        dia, hora, minuto, segundo = match.groups()
        return f"{dia}T{hora}:{minuto}:{segundo}Z"

    if event_time:
        try:
            dt = datetime.fromisoformat(event_time.replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tiene_epi_en_parte(parte: dict[str, Any], tipo_epi: str, min_confidence: float) -> bool:
    """Comprueba si una BodyPart tiene el EPI solicitado cubriéndola con confianza suficiente."""
    for det in parte.get("EquipmentDetections", []):
        if det.get("Type") != tipo_epi:
            continue
        if det.get("Confidence", 0.0) < min_confidence:
            continue
        covers = det.get("CoversBodyPart", {})
        if covers.get("Value") is True and covers.get("Confidence", 0.0) >= min_confidence:
            return True
    return False


def _persona_lleva_epi(person: dict[str, Any], tipo_epi: str, min_confidence: float) -> bool:
    """Comprueba si una persona detectada por Rekognition cumple con un EPI concreto."""
    partes = {bp.get("Name"): bp for bp in person.get("BodyParts", [])}

    if tipo_epi == "HEAD_COVER":
        cabeza = partes.get("HEAD")
        return cabeza is not None and _tiene_epi_en_parte(cabeza, "HEAD_COVER", min_confidence)

    if tipo_epi == "FACE_COVER":
        cara = partes.get("FACE")
        return cara is not None and _tiene_epi_en_parte(cara, "FACE_COVER", min_confidence)

    if tipo_epi == "HAND_COVER":
        manos = [partes[m] for m in ("LEFT_HAND", "RIGHT_HAND") if m in partes]
        if not manos:
            return False
        # Todas las manos visibles deben llevar guante con confianza suficiente
        return all(_tiene_epi_en_parte(mano, "HAND_COVER", min_confidence) for mano in manos)

    return False


def evaluar_personas(
    persons: list[dict[str, Any]],
    epis_obligatorios: list[str],
    min_confidence: float = MIN_CONFIDENCE,
) -> dict[str, Any]:
    """Evalúa todas las personas detectadas frente a los EPIs obligatorios de la zona."""
    total_personas = len(persons)
    if total_personas == 0:
        return {
            "personas": 0,
            "cumplen": 0,
            "porcentaje": 100,
            "faltan": [],
        }

    faltan: list[dict[str, Any]] = []
    for idx, person in enumerate(persons, start=1):
        epis_faltantes = [
            epi
            for epi in epis_obligatorios
            if not _persona_lleva_epi(person, epi, min_confidence)
        ]
        if epis_faltantes:
            faltan.append({"persona": idx, "falta": epis_faltantes})

    cumplen = total_personas - len(faltan)
    porcentaje = round((cumplen / total_personas) * 100)

    return {
        "personas": total_personas,
        "cumplen": cumplen,
        "porcentaje": porcentaje,
        "faltan": faltan,
    }


def construir_mensaje_alerta(inspeccion: dict[str, Any], bucket: str) -> tuple[str, str]:
    """Genera el asunto y el cuerpo del correo SNS según docs/contrato.md."""
    zona = inspeccion["zona"]
    asunto = f"Incumplimiento de EPIs en zona {zona}"[:100]

    lineas_faltan = []
    for item in inspeccion["faltan"]:
        nombres = ", ".join(NOMBRES_EPI.get(e, e) for e in item["falta"])
        lineas_faltan.append(f"  - Persona {item['persona']}: falta {nombres}")

    detalle_faltan = "\n".join(lineas_faltan) if lineas_faltan else "  - Sin detalle"

    cuerpo = (
        f"Se ha detectado un incumplimiento de EPIs.\n\n"
        f"Zona: {zona}\n"
        f"Fecha (UTC): {inspeccion['fecha']}\n"
        f"Personas detectadas: {inspeccion['personas']}\n"
        f"Personas que cumplen: {inspeccion['cumplen']} ({inspeccion['porcentaje']}%)\n"
        f"Detalle de EPIs que faltan:\n"
        f"{detalle_faltan}\n\n"
        f"Imagen: s3://{bucket}/{inspeccion['imagen']}\n"
    )
    return asunto, cuerpo


def procesar_imagen(
    bucket: str,
    clave: str,
    event_time: str | None = None,
    *,
    rekognition_client=None,
    dynamodb_resource=None,
    sns_client=None,
) -> dict[str, Any] | None:
    """Procesa una imagen de S3 de principio a fin y devuelve la inspección guardada."""
    t_inicio = time.perf_counter()

    zona = extraer_zona(clave)
    if zona is None:
        log.warning("Clave ignorada (no sigue fotos/{zona}/{archivo}): %s", clave)
        return None

    if rekognition_client is None or dynamodb_resource is None or sns_client is None:
        def_rek, def_ddb, def_sns = _get_clients()
        rekognition_client = rekognition_client or def_rek
        dynamodb_resource = dynamodb_resource or def_ddb
        sns_client = sns_client or def_sns

    # 1. Leer normativa de la zona
    t0 = time.perf_counter()
    tabla_norm = dynamodb_resource.Table(TABLA_NORMATIVAS)
    resp_norm = tabla_norm.get_item(Key={"zona": zona})
    t_normativa_ms = (time.perf_counter() - t0) * 1000

    normativa = resp_norm.get("Item")
    if not normativa:
        log.warning("No existe normativa en '%s' para la zona '%s'; se omite %s", TABLA_NORMATIVAS, zona, clave)
        return None

    epis_obligatorios = [
        e for e in normativa.get("epis_obligatorios", []) if e in EPIS_VALIDOS
    ]

    # 2. Analizar imagen con Rekognition
    t0 = time.perf_counter()
    params_rek: dict[str, Any] = {
        "Image": {"S3Object": {"Bucket": bucket, "Name": clave}},
    }
    if epis_obligatorios:
        params_rek["SummarizationAttributes"] = {
            "MinConfidence": MIN_CONFIDENCE,
            "RequiredEquipmentTypes": epis_obligatorios,
        }
    resp_rek = rekognition_client.detect_protective_equipment(**params_rek)
    t_rekognition_ms = (time.perf_counter() - t0) * 1000

    # 3. Evaluar cumplimiento
    resultado = evaluar_personas(
        resp_rek.get("Persons", []),
        epis_obligatorios,
        min_confidence=MIN_CONFIDENCE,
    )

    fecha_iso = extraer_fecha_iso(clave, event_time)
    inspeccion = {
        "zona": zona,
        "fecha": fecha_iso,
        "imagen": clave,
        "personas": resultado["personas"],
        "cumplen": resultado["cumplen"],
        "porcentaje": resultado["porcentaje"],
        "faltan": resultado["faltan"],
    }

    # 4. Guardar inspección en DynamoDB
    t0 = time.perf_counter()
    tabla_insp = dynamodb_resource.Table(TABLA_INSPECCIONES)
    tabla_insp.put_item(Item=inspeccion)
    t_guardar_ms = (time.perf_counter() - t0) * 1000

    # 5. Publicar alerta en SNS si hay incumplimiento
    t_sns_ms = 0.0
    alerta_enviada = False
    if inspeccion["cumplen"] < inspeccion["personas"]:
        if TOPIC_ALERTAS_ARN:
            t0 = time.perf_counter()
            asunto, cuerpo = construir_mensaje_alerta(inspeccion, bucket)
            sns_client.publish(
                TopicArn=TOPIC_ALERTAS_ARN,
                Subject=asunto,
                Message=cuerpo,
            )
            t_sns_ms = (time.perf_counter() - t0) * 1000
            alerta_enviada = True
        else:
            log.warning("Hay incumplimiento en '%s' pero TOPIC_ALERTAS_ARN no está configurado", zona)

    t_total_ms = (time.perf_counter() - t_inicio) * 1000
    log.info(
        "Inspeccion completada zona=%s imagen=%s personas=%d cumplen=%d porcentaje=%d%% "
        "alerta=%s tiempos_ms={normativa:%.1f, rekognition:%.1f, guardar:%.1f, sns:%.1f, total:%.1f}",
        zona,
        clave,
        inspeccion["personas"],
        inspeccion["cumplen"],
        inspeccion["porcentaje"],
        alerta_enviada,
        t_normativa_ms,
        t_rekognition_ms,
        t_guardar_ms,
        t_sns_ms,
        t_total_ms,
    )
    return inspeccion


def lambda_handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    """Punto de entrada de AWS Lambda para eventos de S3."""
    records = event.get("Records", [])
    procesadas = []

    for record in records:
        s3_info = record.get("s3", {})
        bucket = s3_info.get("bucket", {}).get("name")
        raw_key = s3_info.get("object", {}).get("key")
        if not bucket or not raw_key:
            log.warning("Registro de evento sin bucket o key: %s", record)
            continue

        clave = unquote_plus(raw_key)
        inspeccion = procesar_imagen(bucket, clave, record.get("eventTime"))
        if inspeccion is not None:
            procesadas.append(inspeccion)

    return {
        "procesadas": len(procesadas),
        "inspecciones": procesadas,
    }
