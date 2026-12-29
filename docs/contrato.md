# Contrato entre bloques (propuesta de A, revisadla entre todos)

Es lo que cada bloque necesita saber de los demás. Si algo cambia, se actualiza aquí **antes** de cambiar el código.

## Zonas
`andamios`, `corte`, `almacen` (en minúsculas, sin tildes ni espacios).

## Nombres de recursos (definidos en `infra/main.tf`)
Usad siempre `local.xxx`, no escribáis los nombres a mano.

| Recurso | Local | Quién lo crea |
|---|---|---|
| Bucket de fotos | `local.bucket_fotos` | C (`s3.tf`) |
| Bucket de la web | `local.bucket_web` | D (`api.tf`) |
| Tabla Normativas | `local.tabla_normativas` | C (`datos.tf`) |
| Tabla Inspecciones | `local.tabla_inspecciones` | C (`datos.tf`) |
| Topic SNS de alertas | `local.topic_alertas` | C (`datos.tf`) |
| Lambda de detección | `local.lambda_evaluar` | B (`lambda_epis.tf`) |
| Lambda de consulta | `local.lambda_consultar` | D (`api.tf`) |
| Rol de todas las Lambdas | `local.lab_role_arn` (LabRole) | ya existe |

## 1. Cámaras → gateway (A)
`POST /foto`, formulario multipart con los campos `zona` e `imagen` (JPG o PNG, menos de 10 MB).
Respuesta `201`: `{"ok": true, "clave": "fotos/andamios/2026-12-29T12-50-48-453756Z.jpg", "pod": "epis-gateway-xxxx"}`

## 2. Fotos en S3 (A escribe, C crea el bucket, B lee)
- Ruta: `fotos/{zona}/{fecha}.{jpg|png}`, con la fecha en UTC con formato `AAAA-MM-DDTHH-MM-SS-ffffffZ`.
- La zona se saca de la ruta: `clave.split("/")[1]`.
- La notificación de S3 a la Lambda de B debe usar el prefijo `fotos/`.

## 3. Tabla Normativas (C crea, B lee)
| Campo | Tipo | Ejemplo |
|---|---|---|
| `zona` (clave de partición) | String | `andamios` |
| `epis_obligatorios` | Lista de String | `["HEAD_COVER", "HAND_COVER"]` |

Valores válidos (los de Rekognition): `HEAD_COVER` (casco), `FACE_COVER` (mascarilla), `HAND_COVER` (guantes).

## 4. Tabla Inspecciones (B escribe, D lee)
| Campo | Tipo | Ejemplo |
|---|---|---|
| `zona` (clave de partición) | String | `andamios` |
| `fecha` (clave de ordenación) | String ISO 8601 | `2026-12-29T12:50:48Z` |
| `imagen` | String | `fotos/andamios/2026-...jpg` |
| `personas` | Number | `4` |
| `cumplen` | Number | `3` |
| `porcentaje` | Number | `75` |
| `faltan` | Lista | `[{"persona": 2, "falta": ["HEAD_COVER"]}]` |

## 5. Aviso por SNS (B publica, C crea el topic)
Solo si `cumplen < personas`. Asunto: `Incumplimiento de EPIs en zona <zona>`.
Cuerpo: zona, fecha, personas, cuántas cumplen, qué falta y la ruta de la imagen.

## 6. API (D)
- `GET /zonas` → lista de zonas con el último % de cumplimiento
- `GET /inspecciones?zona=andamios&desde=2026-12-29` → inspecciones de esa zona
- `GET /cumplimiento?zona=andamios` → % medio por día
