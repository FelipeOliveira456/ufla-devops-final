# Auth Service — Trabalho Final de DevOps

Microsserviço simples de **autenticação**, em **Python / FastAPI**, com pipeline
de **CI/CD no GitHub Actions**, deploy em **Kubernetes** (no pipeline) e job do
**Nomad** (executado localmente).

Autores: Felipe Geraldo de Oliveira (202310174) e Dominic Laércio Braz Dias (202110161).

## O que o serviço faz

- **Cadastro** (`POST /auth/register`): nome, e-mail e senha (mínimo 8 caracteres). E-mail duplicado → `409`.
- **Login** (`POST /auth/login`): devolve um **token JWT** (HS256, validade de 1 h). Senha errada e e-mail inexistente têm a mesma resposta (`401`).
- **Usuário logado** (`GET /auth/me`): lê o header `Authorization: Bearer <token>`.
- **Verificação de token** (`POST /auth/verify`): para outros microsserviços perguntarem "esse token é válido?".

Segurança: senhas guardadas com **scrypt** e sal aleatório (nunca em texto puro, nunca devolvidas pela API);
tokens com expiração obrigatória e assinados com `JWT_SECRET`, que no cluster vem de um Secret.

### Rotas

| Rota | Função |
|------|--------|
| `POST /auth/register` | `{"nome": "Maria", "email": "maria@exemplo.com", "senha": "senha-segura-123"}` |
| `POST /auth/login` | `{"email": "...", "senha": "..."}` → `{"access_token": "...", "token_type": "bearer", "expires_in": 3600}` |
| `GET /auth/me` | dados do usuário do token |
| `POST /auth/verify` | `{"token": "..."}` → `{"valido": true, "usuario_id": 1, ...}` |
| `GET /health` | liveness |
| `GET /ready` | readiness: `200` só se o banco responde |
| `GET /api/info` | versão, modo do banco e instância que respondeu |
| `GET /docs` | documentação interativa (OpenAPI) |

## Estrutura

```
app/
  main.py        rotas FastAPI
  security.py    hash de senha (scrypt) e JWT
  database.py    PostgreSQL ou SQLite
  config.py      variáveis de ambiente
tests/           testes unitários (segurança, rotas de autenticação, operação)
Dockerfile       multi-stage, usuário não-root, HEALTHCHECK
k8s/             manifestos Kubernetes (kustomize)
nomad/auth-service.nomad.hcl    job do Nomad
.github/workflows/ci-cd.yml     pipeline: test -> build -> deploy
```

## Rodando local

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest --cov=app                 # testes
uvicorn app:api --reload         # http://localhost:8000  (docs em /docs)
```

Sem variáveis de ambiente a API sobe sozinha (SQLite + chave JWT aleatória, só para desenvolvimento).
Com `DATABASE_URL` (PostgreSQL) e `JWT_SECRET` ela usa o banco real.

```bash
docker build -t auth-service .
docker run --rm -p 8000:8000 auth-service

curl -X POST localhost:8000/auth/register -H 'Content-Type: application/json' \
  -d '{"nome":"Maria","email":"maria@exemplo.com","senha":"senha-segura-123"}'
TOKEN=$(curl -s -X POST localhost:8000/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"maria@exemplo.com","senha":"senha-segura-123"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl localhost:8000/auth/me -H "Authorization: Bearer $TOKEN"
```

## Pipeline (`.github/workflows/ci-cd.yml`)

Dispara em Pull Request, em push na `main` e manualmente.

```
test ──> build ──> deploy-kubernetes
```

| Job | O que faz | Roda em |
|-----|-----------|---------|
| `test` | instala dependências, `ruff check`, `pytest` com cobertura (artifact `cobertura`) | PR e main |
| `build` | `docker build` com cache, smoke test do container (`/health`, `/api/info`), salva a imagem como artifact e, na `main`, publica no GHCR (`ghcr.io/<dono>/auth-service:<sha>` e `:latest`) | PR e main |
| `deploy-kubernetes` | cria um cluster **kind** no runner, carrega a imagem, cria o Secret, aplica `k8s/` com kustomize, espera os rollouts e testa o fluxo real: cadastro, login, `/auth/me` com token e `401` sem token | main |

Decisões:

- **Deploy sem infraestrutura externa.** O runner do Actions vira o ambiente de
  deploy: um cluster efêmero **kind** recebe os manifestos reais e passa por um
  smoke test. Não depende de servidor pago nem de credenciais de nuvem.
- **Nomad fora do pipeline.** O job é entregue no repositório e executado
  localmente com `nomad agent -dev` (seção abaixo).
- **A imagem é construída uma vez.** O job `build` gera a imagem, o deploy usa
  exatamente a mesma (artifact), e a tag é o SHA do commit, o que torna cada
  deploy rastreável e evita `latest` ambíguo.
- **Deploy só na `main`.** Em PR roda teste e build; o deploy não executa.
- **Segredos fora do Git.** A senha do PostgreSQL e o `JWT_SECRET` são gerados em
  cada execução (`openssl rand`) e entram no cluster em tempo de deploy.

## Kubernetes (`k8s/`)

| Arquivo | Recurso |
|---------|---------|
| `namespace.yaml` | namespace `auth` |
| `configmap.yaml` | configuração não secreta (nome do banco, validade do token) |
| `postgres.yaml` | PostgreSQL: StatefulSet + PVC de 1Gi + Service headless |
| `api-deployment.yaml` | API: 2 réplicas, rolling update sem indisponibilidade, probes `startup`/`liveness` em `/health` e `readiness` em `/ready`, limites de recursos, não-root |
| `api-service.yaml`, `api-ingress.yaml` | Service e Ingress da API |
| `kustomization.yaml` | junta tudo e define a tag da imagem |

As 2 réplicas compartilham o mesmo `JWT_SECRET` (do Secret), então um token
emitido por uma é aceito pela outra.

O Secret `auth-segredos` **não está no repositório**. Para aplicar à mão:

```bash
kubectl apply -f k8s/namespace.yaml
kubectl -n auth create secret generic auth-segredos \
  --from-literal=POSTGRES_PASSWORD="$(openssl rand -hex 16)" \
  --from-literal=JWT_SECRET="$(openssl rand -hex 32)"
kubectl apply -k k8s/
kubectl -n auth port-forward svc/api 8080:80     # http://localhost:8080/docs
```

Cluster local:

```bash
kind create cluster --name auth
docker build -t ghcr.io/felipeoliveira456/auth-service:latest .
kind load docker-image ghcr.io/felipeoliveira456/auth-service:latest --name auth
```

## Nomad (`nomad/auth-service.nomad.hcl`)

Um job `auth-service` com um grupo e duas tasks Docker na mesma rede: `postgres`
(PostgreSQL, sidecar de `prestart`) e `api`. A API usa porta dinâmica,
registra-se como serviço nativo do Nomad com health check HTTP em `/ready`, e o
`update` faz rolling deploy com `auto_revert`. Senha do banco e `JWT_SECRET` são
`variable` sem valor padrão.

```bash
nomad agent -dev &                       # agente local (precisa de Docker)
docker build -t auth-service:local .
nomad job run \
  -var="postgres_password=$(openssl rand -hex 16)" \
  -var="jwt_secret=$(openssl rand -hex 32)" \
  -var="imagem=auth-service:local" nomad/auth-service.nomad.hcl
nomad service info auth-service-api      # endereço e porta da API
nomad job stop -purge auth-service
```

## Fluxo de contribuição

Branches `feature/*` entram na `develop`; a `develop` entra na `main`, e o push
na `main` dispara o pipeline.
