from app import app


def client():
    return app.test_client()


def test_health():
    r = client().get("/health")
    assert r.status_code == 200 and r.json["status"] == "ok"


def test_quiz_hides_answers():
    r = client().get("/api/quiz")
    assert r.status_code == 200
    assert len(r.json["questions"]) == 5
    assert all("answer" not in q for q in r.json["questions"])


def test_submit_scores():
    r = client().post("/api/submit", json={"answers": {"1": 1, "2": 0, "3": 0, "4": 0, "5": 0}})
    assert r.json["score"] == 4 and r.json["total"] == 5


def test_burn_bounded():
    r = client().get("/api/burn?ms=20")
    assert r.status_code == 200 and r.json["iterations"] > 0
    r = client().get("/api/burn?ms=999999")  # bị chặn ở 2000ms
    assert r.json["ms"] == 2000
