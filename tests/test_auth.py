from app import config, security


def test_cadastro_nao_devolve_senha(usuario):
    dados, resposta = usuario
    assert resposta["email"] == dados["email"]
    assert "senha" not in resposta and "senha_hash" not in resposta


def test_email_duplicado(cliente, usuario):
    dados, _ = usuario
    r = cliente.post("/auth/register", json=dados)
    assert r.status_code == 409


def test_email_e_normalizado(cliente, usuario):
    dados, _ = usuario
    r = cliente.post("/auth/register", json={**dados, "email": dados["email"].upper()})
    assert r.status_code == 409


def test_cadastro_invalido(cliente):
    base = {"nome": "Ana", "email": "ana@exemplo.com", "senha": "senha-segura-123"}
    assert cliente.post("/auth/register", json={**base, "senha": "curta"}).status_code == 422
    assert cliente.post("/auth/register", json={**base, "email": "sem-arroba"}).status_code == 422
    assert cliente.post("/auth/register", json={**base, "nome": "A"}).status_code == 422


def test_login_devolve_token(cliente, usuario):
    dados, _ = usuario
    r = cliente.post("/auth/login", json={"email": dados["email"], "senha": dados["senha"]})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["token_type"] == "bearer"
    assert corpo["expires_in"] == config.TOKEN_TTL
    claims = security.validar_token(corpo["access_token"], config.JWT_SECRET)
    assert claims["email"] == dados["email"]


def test_login_senha_errada_e_email_inexistente_tem_a_mesma_resposta(cliente, usuario):
    dados, _ = usuario
    errada = cliente.post("/auth/login", json={"email": dados["email"], "senha": "errada-errada"})
    inexistente = cliente.post("/auth/login", json={"email": "ninguem@exemplo.com", "senha": "x"})
    assert errada.status_code == inexistente.status_code == 401
    assert errada.json() == inexistente.json()


def test_me_com_token(cliente, usuario, token):
    dados, resposta = usuario
    r = cliente.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["id"] == resposta["id"]
    assert r.json()["email"] == dados["email"]


def test_me_sem_token_ou_com_token_ruim(cliente):
    assert cliente.get("/auth/me").status_code == 401
    assert cliente.get("/auth/me", headers={"Authorization": "Bearer lixo"}).status_code == 401
    assert cliente.get("/auth/me", headers={"Authorization": "Basic abc"}).status_code == 401


def test_me_com_token_expirado(cliente, usuario):
    _, resposta = usuario
    expirado = security.criar_token(resposta, config.JWT_SECRET, -5)
    r = cliente.get("/auth/me", headers={"Authorization": f"Bearer {expirado}"})
    assert r.status_code == 401


def test_verify(cliente, usuario, token):
    _, resposta = usuario
    ok = cliente.post("/auth/verify", json={"token": token}).json()
    assert ok["valido"] is True
    assert ok["usuario_id"] == resposta["id"]
    assert cliente.post("/auth/verify", json={"token": "lixo"}).json() == {"valido": False}
