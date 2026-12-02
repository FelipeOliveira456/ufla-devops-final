# Job do Nomad para o Auth Service: API + PostgreSQL.
#
# Um unico grupo com duas tasks (driver docker): PostgreSQL (postgres) e a API.
# Os containers usam a rede do host (network_mode = "host"), entao a API fala
# com o banco em 127.0.0.1. As duas portas sao dinamicas, para nao colidir com
# um PostgreSQL ou outro servico que ja exista na maquina. O postgres e um
# sidecar de prestart: sobe antes da API.
#
# Uso:
#   nomad job run -var="postgres_password=..." -var="jwt_secret=..." \
#     -var="imagem=auth-service:local" nomad/auth-service.nomad.hcl

variable "imagem" {
  type        = string
  description = "Imagem da API (a tag e o SHA do commit, definido pelo pipeline)"
  default     = "ghcr.io/felipeoliveira456/auth-service:latest"
}

variable "jwt_secret" {
  type        = string
  description = "Chave que assina os tokens JWT. Sem default: passe com -var ou NOMAD_VAR_jwt_secret."
}

variable "postgres_password" {
  type        = string
  description = "Senha do PostgreSQL. Sem default: passe com -var ou NOMAD_VAR_postgres_password."
}

job "auth-service" {
  datacenters = ["dc1"]
  type        = "service"

  update {
    max_parallel      = 1
    min_healthy_time  = "5s"
    healthy_deadline  = "3m"
    progress_deadline = "5m"
    auto_revert       = true
  }

  group "auth" {
    count = 1

    network {
      mode = "host"

      port "http" {}
      port "pg" {}
    }

    restart {
      attempts = 3
      interval = "2m"
      delay    = "10s"
      mode     = "fail"
    }

    task "postgres" {
      driver = "docker"

      lifecycle {
        hook    = "prestart"
        sidecar = true
      }

      config {
        image        = "postgres:16-alpine"
        network_mode = "host"
        args         = ["-p", "${NOMAD_PORT_pg}"]
      }

      env {
        POSTGRES_DB       = "auth"
        POSTGRES_PASSWORD = var.postgres_password
      }

      resources {
        cpu    = 200
        memory = 256
      }

      service {
        name     = "auth-service-postgres"
        provider = "nomad"
        port     = "pg"

        check {
          type     = "tcp"
          interval = "5s"
          timeout  = "3s"
        }
      }
    }

    task "api" {
      driver = "docker"

      config {
        image      = var.imagem
        force_pull   = false
        network_mode = "host"
        command    = "uvicorn"
        args       = ["app:api", "--host", "0.0.0.0", "--port", "${NOMAD_PORT_http}"]
      }

      env {
        DATABASE_URL = "postgresql://postgres:${var.postgres_password}@127.0.0.1:${NOMAD_PORT_pg}/auth"
        JWT_SECRET   = var.jwt_secret
        TOKEN_TTL    = "3600"
      }

      resources {
        cpu    = 200
        memory = 128
      }

      service {
        name     = "auth-service-api"
        provider = "nomad"
        port     = "http"
        tags     = ["api", "auth"]

        check {
          name     = "ready"
          type     = "http"
          path     = "/ready"
          interval = "5s"
          timeout  = "3s"
        }
      }
    }
  }
}
