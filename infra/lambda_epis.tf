# =============================================================
#  lambda_epis.tf  (bloque B)  -  Lambda de detección de EPIs
#  Usa los locals definidos en infra/main.tf sin acoplarse a
#  los nombres internos de los recursos de C (s3.tf / datos.tf).
# =============================================================

data "archive_file" "evaluar_epis" {
  type        = "zip"
  source_file = "${path.module}/../lambdas/evaluar_epis/lambda_function.py"
  output_path = "${path.module}/.terraform/evaluar_epis.zip"
}

resource "aws_cloudwatch_log_group" "evaluar_epis" {
  name              = "/aws/lambda/${local.lambda_evaluar}"
  retention_in_days = 14
}

resource "aws_lambda_function" "evaluar_epis" {
  function_name    = local.lambda_evaluar
  description      = "Analiza fotos en S3 con Rekognition PPE, guarda la inspección en DynamoDB y alerta por SNS"
  role             = local.lab_role_arn
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  filename         = data.archive_file.evaluar_epis.output_path
  source_code_hash = data.archive_file.evaluar_epis.output_base64sha256
  timeout          = 30
  memory_size      = 256

  environment {
    variables = {
      TABLA_NORMATIVAS   = local.tabla_normativas
      TABLA_INSPECCIONES = local.tabla_inspecciones
      TOPIC_ALERTAS_ARN  = "arn:aws:sns:${var.region}:${local.cuenta}:${local.topic_alertas}"
      MIN_CONFIDENCE     = "80"
    }
  }

  depends_on = [aws_cloudwatch_log_group.evaluar_epis]
}

# Permiso para que el bucket S3 de fotos (creado por C en s3.tf) invoque esta Lambda
resource "aws_lambda_permission" "s3_invocar_evaluar_epis" {
  statement_id   = "AllowExecutionFromS3BucketFotos"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.evaluar_epis.function_name
  principal      = "s3.amazonaws.com"
  source_arn     = "arn:aws:s3:::${local.bucket_fotos}"
  source_account = local.cuenta
}

output "lambda_evaluar_nombre" {
  value = aws_lambda_function.evaluar_epis.function_name
}

output "lambda_evaluar_arn" {
  value = aws_lambda_function.evaluar_epis.arn
}
