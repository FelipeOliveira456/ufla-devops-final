def test_health(cliente):
    r = cliente.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_no_modo_autonomo(cliente):
    r = cliente.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "banco": "ok"}


def test_info(cliente):
    corpo = cliente.get("/api/info").json()
    assert corpo["aplicacao"] == "auth-service"
    assert corpo["banco"] == "sqlite"
