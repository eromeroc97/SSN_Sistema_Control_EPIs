# Bloque B · Lambda `evaluar_epis` (Detección de EPIs)

Función AWS Lambda que analiza cada foto subida a S3 bajo `fotos/{zona}/{fecha}.{jpg|png}`:

1. Extrae la `zona` y la `fecha` (ISO 8601) a partir de la clave del objeto en S3.
2. Consulta en DynamoDB (`epis-normativas`) los `epis_obligatorios` de esa zona (`HEAD_COVER`, `FACE_COVER`, `HAND_COVER`).
3. Llama a **Amazon Rekognition** (`DetectProtectiveEquipment`) con umbral de confianza del 80%.
4. Evalúa persona por persona si lleva todos los EPIs obligatorios y calcula `personas`, `cumplen`, `porcentaje` y `faltan`.
5. Guarda la inspección en DynamoDB (`epis-inspecciones`) con el formato de `docs/contrato.md`.
6. Si `cumplen < personas`, publica un aviso en SNS (`epis-alertas`).
7. Registra en CloudWatch los tiempos de respuesta de cada paso (`normativa`, `rekognition`, `guardar`, `sns`, `total`).

## Variables de entorno

Configuradas automáticamente en `infra/lambda_epis.tf` usando los `local.*` de `infra/main.tf`:

- `TABLA_NORMATIVAS` (`epis-normativas`)
- `TABLA_INSPECCIONES` (`epis-inspecciones`)
- `TOPIC_ALERTAS_ARN` (`arn:aws:sns:<region>:<cuenta>:epis-alertas`)
- `MIN_CONFIDENCE` (`80`)

## Despliegue con Terraform

Desde la carpeta `infra/` (con el Learner Lab arrancado y credenciales en `~/.aws/credentials`):

```powershell
cd infra
terraform init
terraform plan
terraform apply
```

> `infra/lambda_epis.tf` incluye `aws_lambda_permission` para que el bucket S3 de fotos (`epis-fotos-<cuenta>`, creado por el Bloque C en `infra/s3.tf`) pueda invocar esta Lambda al configurar su notificación.
