# =============================================================
#  main.tf  (bloque A)  -  Configuración común de Terraform
#  Lo usan todos los .tf de la carpeta infra/:
#    s3.tf y datos.tf (C), lambda_epis.tf (B), api.tf (D)
# =============================================================

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "region" {
  description = "Región de AWS (el enunciado pide us-east-1)"
  type        = string
  default     = "us-east-1"
}

variable "proyecto" {
  description = "Prefijo de los nombres de todos los recursos"
  type        = string
  default     = "epis"
}

variable "email_alertas" {
  description = "Correo que recibe los avisos de SNS (lo usa C en datos.tf)"
  type        = string
  default     = "David.Gutierrez7@alu.uclm.es"
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Proyecto = "SSN-Sistema-Control-EPIs"
    }
  }
}

# Cuenta actual: se usa para que el nombre del bucket sea único en cada Learner Lab
data "aws_caller_identity" "actual" {}

# En el Learner Lab no se pueden crear roles: todas las Lambdas usan LabRole
data "aws_iam_role" "lab_role" {
  name = "LabRole"
}

# Nombres comunes: usadlos siempre desde aquí (local.xxx), no los escribáis a mano
locals {
  cuenta = data.aws_caller_identity.actual.account_id

  bucket_fotos       = "${var.proyecto}-fotos-${local.cuenta}" # C (s3.tf)
  bucket_web         = "${var.proyecto}-web-${local.cuenta}"   # D (api.tf)
  tabla_normativas   = "${var.proyecto}-normativas"            # C (datos.tf)
  tabla_inspecciones = "${var.proyecto}-inspecciones"          # C (datos.tf)
  topic_alertas      = "${var.proyecto}-alertas"               # C (datos.tf)
  lambda_evaluar     = "${var.proyecto}-evaluar-epis"          # B (lambda_epis.tf)
  lambda_consultar   = "${var.proyecto}-consultar-cumplimiento" # D (api.tf)

  lab_role_arn = data.aws_iam_role.lab_role.arn
}

output "cuenta" {
  value = local.cuenta
}

# Lo lee k8s/desplegar.ps1 para configurar el gateway
output "bucket_fotos" {
  value = local.bucket_fotos
}
