# =============================================================
#  datos.tf  (bloque C)  -  Tablas DynamoDB y avisos por SNS
# =============================================================

resource "aws_dynamodb_table" "normativas" {
  name         = local.tabla_normativas
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "zona"

  attribute {
    name = "zona"
    type = "S"
  }
}

resource "aws_dynamodb_table" "inspecciones" {
  name         = local.tabla_inspecciones
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "zona"
  range_key    = "fecha"

  attribute {
    name = "zona"
    type = "S"
  }

  attribute {
    name = "fecha"
    type = "S"
  }
}

# Normativas de ejemplo: se editan en datos/normativas.json
locals {
  normativas = jsondecode(file("${path.module}/../datos/normativas.json"))
}

resource "aws_dynamodb_table_item" "normativa" {
  for_each = local.normativas

  table_name = aws_dynamodb_table.normativas.name
  hash_key   = aws_dynamodb_table.normativas.hash_key

  item = jsonencode({
    zona              = { S = each.key }
    epis_obligatorios = { L = [for epi in each.value : { S = epi }] }
  })
}

resource "aws_sns_topic" "alertas" {
  name = local.topic_alertas
}

# AWS envía un correo de confirmación: hasta aceptarlo no llegan avisos
resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alertas.arn
  protocol  = "email"
  endpoint  = var.email_alertas
}

output "topic_alertas_arn" {
  value = aws_sns_topic.alertas.arn
}
