from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}


def test_eval_token_and_search():
    token = client.post("/api/eval/token", json=PROFILE).json()["token"]
    res = client.get("/api/restaurants", params={"max_eta": 45},
                     headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200 and res.json()
    assert all(r["eta_minutes"] <= 45 and "description" not in r for r in res.json())


def test_bad_token_rejected():
    res = client.get("/api/restaurants", headers={"Authorization": "Bearer nope"})
    assert res.status_code == 401
