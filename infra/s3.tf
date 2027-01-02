# =============================================================
#  s3.tf  (bloque C)  -  Bucket de fotos y aviso a la Lambda
# =============================================================

resource "aws_s3_bucket" "fotos" {
  bucket        = local.bucket_fotos
  force_destroy = true # permite "terraform destroy" aunque haya fotos
}

# Las fotos muestran trabajadores: el bucket nunca es público
resource "aws_s3_bucket_public_access_block" "fotos" {
  bucket                  = aws_s3_bucket.fotos.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Cifrado en reposo
resource "aws_s3_bucket_server_side_encryption_configuration" "fotos" {
  bucket = aws_s3_bucket.fotos.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Las fotos se borran solas: menos coste y menos datos personales guardados
resource "aws_s3_bucket_lifecycle_configuration" "fotos" {
  bucket = aws_s3_bucket.fotos.id

  rule {
    id     = "caducar-fotos"
    status = "Enabled"

    filter {
      prefix = "fotos/"
    }

    expiration {
      days = 30
    }
  }
}

# Cada foto nueva en fotos/ invoca la Lambda de detección (bloque B)
resource "aws_s3_bucket_notification" "fotos" {
  bucket = aws_s3_bucket.fotos.id

  lambda_function {
    lambda_function_arn = "arn:aws:lambda:${var.region}:${local.cuenta}:function:${local.lambda_evaluar}"
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = "fotos/"
  }

  # S3 rechaza la notificación si la Lambda y su permiso no existen todavía
  depends_on = [aws_lambda_permission.s3_invocar_evaluar_epis]
}
