async def test_health_endpoint(api_client):
    resp = await api_client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["postgres"] is True
    assert data["redis"] is True
    assert data["checkpointer"] is True
    assert data["integrations_mode"] == "MOCK"
