"""Check observed-period denominators, profile isolation and deterministic similarity."""
import pandas as pd

from app.ingestion import import_frame


def publish(client):
    rows = [
        ("a", "1", 1, 7, True, True), ("b", "1", 1, 2, False, None),
        ("a", "1", 2, 6, True, False), ("c", "1", 2, 3, None, True),
        ("b", "2", 4, 3, False, True), ("d", "3", 4, 11, None, None),
    ]
    frame = pd.DataFrame([dict(user_id=u, video_id=v, period=f"2024-01-{day:02d}",
                               watch_time=watch, duration=10, liked=like, commented=comment,
                               category="音乐") for u, v, day, watch, like, comment in rows])
    import_frame(client.app.state.engine, frame, "shortvideo", "fixture")


def test_retention_excludes_unobserved_days_and_uses_first_seen(client):
    publish(client)
    full = client.get("/api/behavior-insights").json()
    assert full["retention"][0] == {"gap": 1, "count": 1, "base": 2, "rate": .5}
    assert full["retention"][1]["rate"] is None
    assert full["repeat"] == {"count": 1, "base": 5, "rate": .2}
    assert full["hours"] == []
    assert full["pairs"][0]["count"] == 1 and full["pairs"][0]["base"] == 3
    part = client.get("/api/behavior-insights?start=2024-01-02&end=2024-01-04").json()
    assert (part["new"], part["returning"]) == (2, 2)
    assert [v["views"] for v in part["comparison"]] == [2, 2]
    previous = client.get("/api/behavior-insights?start=2024-01-02&end=2024-01-02&comparison=previous").json()
    assert [v["start"] for v in previous["comparison"]] == ["2024-01-01", "2024-01-02"]
    assert client.get("/api/behavior-insights?category=不存在").json()["rows"] == 0
    assert client.get("/api/behavior-insights?week=0").status_code == 422
    assert client.get("/api/behavior-insights?start=2024-02-01&end=2024-01-01").status_code == 422


def test_filtered_profile_and_sparse_fallback(client):
    publish(client)
    result = client.get("/api/profile-insights?user_id=a").json()
    assert result["views"] == 2 and result["active"] == 2 and result["peers"]["reason"]
    assert result["feedback"][0]["base"] == 2
    assert [p["rows"] for p in result["changes"]] == [1, 1]
    assert client.get("/api/profile-insights?user_id=b&start=2024-01-02").json()["changes"] == []
    assert client.get("/api/profile-insights?user_id=c&end=2024-01-01").status_code == 404
    assert client.get("/api/profile-insights?user_id=a&dataset_id=vk_lsvd").status_code == 409


def test_group_is_deterministic_excludes_self_and_unknown_feedback(client, sample):
    frame = sample.drop(columns=["liked"]).copy()
    frame.loc[frame.user_id == "a", "watch_time"] = 2
    frame.loc[frame.user_id == "b", "watch_time"] = 5
    frame.loc[frame.user_id == "c", "watch_time"] = 10
    import_frame(client.app.state.engine, frame, "shortvideo", "profiles")
    path = "/api/profile-insights?user_id=a"
    result = client.get(path).json()
    assert result == client.get(path).json()
    assert result["peers"]["clusters"] == 3
    assert {r["user_id"] for r in result["peers"]["neighbors"]} == {"b", "c"}
    assert "点赞" not in [r["name"] for r in result["feedback"]]
    assert sum(v["count"] for v in client.get("/api/behavior-insights").json()["hours"]) == len(sample)


def test_week_zero_observations_do_not_invent_times(client, sample):
    frame = sample.drop(columns=["period", "event_time", "category"]).copy()
    frame["week"] = [0] * 15 + [1] * 15
    import_frame(client.app.state.engine, frame, "vk_lsvd", "weekly")
    data = client.get("/api/behavior-insights?dataset_id=vk_lsvd").json()
    assert data["hours"] == [] and data["categories"] == []
    assert data["retention"][0] == {"gap": 1, "count": 3, "base": 3, "rate": 1.0}
    single = client.get("/api/behavior-insights?dataset_id=vk_lsvd&week=0").json()
    assert single["periods"] == 1 and single["comparison"] is None
    profile = client.get("/api/profile-insights?dataset_id=vk_lsvd&user_id=a").json()
    assert profile["peak"] is None and len(profile["changes"]) == 2
    assert not profile["has_category"] and "15s" in profile["changes"][0]["top"][0]["name"]


def test_recommendation_evidence_uses_only_training_contributors(monkeypatch):
    from app import recommendation
    train = pd.DataFrame([dict(user_id=u, video_id=v, title=v, category="样例", watch_time=5, liked=False)
                          for u, v in [("target", "seed"), ("other", "seed"), ("other", "similar"), ("third", "pop")]])
    monkeypatch.setattr(recommendation, "split_data", lambda _: (train, None, None))
    items = recommendation.recommend(train, "target", 2)["items"]
    assert [v["video_id"] for v in items] == ["similar", "pop"]
    assert "seed" in items[0]["reason"] and "0.707" in items[0]["reason"]
    assert "回退" in items[1]["reason"] and "1 条" in items[1]["reason"]
