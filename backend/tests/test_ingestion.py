import pandas as pd
import pytest

from app.ingestion import import_frame, normalize
from app.storage import get_dataset


def test_tag_expansion_merges_same_event_preserves_replay_and_new_exposure():
    frame = pd.DataFrame([
        dict(user_id="1", pid="v", exposed_time=1663300000, p_date=20220916, watch_time=20, duration=10, tag_name="a", cvm_like=True),
        dict(user_id="1", pid="v", exposed_time=1663300000, p_date=20220916, watch_time=20, duration=10, tag_name="b", cvm_like=True),
        dict(user_id="1", pid="v", exposed_time=1663301000, p_date=20220916, watch_time=2, duration=10, tag_name="c", cvm_like=False),
        dict(user_id="2", pid="v", exposed_time=1663301000, p_date=20220916, watch_time=-1, duration=10, tag_name="d", cvm_like=False),
    ])
    clean, quality, caps = normalize(frame, "shortvideo")
    assert len(clean) == 2
    assert quality["duplicates"] == 1
    assert quality["invalid_rows"] == 1
    assert clean.iloc[0].watch_ratio == 2
    assert clean.iloc[0].tags == "a、b"
    assert bool(clean.iloc[0].liked)
    assert caps["like"] is True


def test_missing_timestamp_never_merges_distinct_same_week_exposures():
    frame = pd.DataFrame([dict(user_id="1", item_id="2", week="week_1", timespent=5, duration=10)] * 2)
    clean, quality, caps = normalize(frame, "vk_lsvd")
    assert len(clean) == 2
    assert quality["duplicates"] == 0
    assert caps["precise_time"] is False
    assert caps["like"] is False


def test_comment_open_is_not_posted_comment():
    frame = pd.DataFrame([dict(user_id="1", item_id="2", week="1", timespent=5, duration=10, comment_open=True)])
    clean, _, caps = normalize(frame, "vk_lsvd")
    assert caps["comment"] is False
    assert not clean.iloc[0].commented


def test_numeric_boolean_with_null_and_nonfinite_rows():
    frame = pd.DataFrame([
        dict(user_id="1", pid="v", exposed_time=1663300000, p_date=20220916, watch_time=5, duration=10, cvm_like=1.0),
        dict(user_id="2", pid="v", exposed_time=1663300001, p_date=20220916, watch_time=5, duration=10, cvm_like=None),
        dict(user_id="3", pid="v", exposed_time=float("inf"), p_date=20220916, watch_time=5, duration=10, cvm_like=0.0),
        dict(user_id="4", pid="v", exposed_time=1663300002, p_date=20220916, watch_time=5, duration=0, cvm_like=0.0),
    ])
    clean, quality, _ = normalize(frame, "shortvideo")
    assert quality["invalid_rows"] == 2
    assert clean.liked.tolist() == [True, False]


def test_extreme_finite_durations_cannot_create_infinite_derived_metrics():
    frame = pd.DataFrame([
        dict(user_id="1", video_id="v", event_time=1663300000, period="2022-09-16", watch_time=1e300, duration=1e-300),
        dict(user_id="2", video_id="v", event_time=1663300001, period="2022-09-16", watch_time=20, duration=10),
    ])
    clean, quality, _ = normalize(frame, "shortvideo")
    assert quality["invalid_rows"] == 1
    assert clean.watch_ratio.tolist() == [2]


def test_failed_replace_keeps_previous_version(client, sample):
    before = get_dataset(client.app.state.engine, "shortvideo")
    with pytest.raises(ValueError, match="必要字段"):
        import_frame(client.app.state.engine, sample.drop(columns="duration"), "shortvideo", "invalid")
    after = get_dataset(client.app.state.engine, "shortvideo")
    assert after["version"] == before["version"]
    assert client.get("/api/behaviors").json()["total"] == len(sample)


def test_version_is_independent_of_column_order_and_integer_float_inference(client, sample):
    first = import_frame(client.app.state.engine, sample, "shortvideo", "API-like source")
    frame = sample[list(reversed(sample.columns))].copy()
    frame["watch_time"] = frame.watch_time.astype(float)
    frame["duration"] = frame.duration.astype(float)
    frame["event_time"] = frame.event_time.astype(float)
    second = import_frame(client.app.state.engine, frame, "shortvideo", "CLI-like source")
    assert first["version"] == second["version"]
