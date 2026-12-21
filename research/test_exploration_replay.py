import hashlib
import json

import pandas as pd
import pytest

from research.verify_exploration import exploration, verify


def test_replay_requires_the_exact_report_and_version(tmp_path):
    rows = [{"dataset_id":"shortvideo", "user_id":str(i % 3), "video_id":str(i % 4),
             "event_time":1663259771 + 3600 * 6 * i, "watch_time":8, "liked":False,
             "known_fields":"{}", "category":"生活"} for i in range(24)]
    path = tmp_path / "data.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {"dataset_id":"shortvideo", "version":"v1", "snapshot_sha256":digest, "rows":len(rows)}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    report = {"available":True, **exploration.study(frame, "v1", digest)}
    file = tmp_path / "report.json"
    file.write_text(json.dumps(report), encoding="utf8")
    assert verify(file,tmp_path)["runs"] == 135
    report["windows"][0]["cells"][0]["models"]["popular"]["hits"] = 99
    file.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(ValueError, match="重新评估"):
        verify(file,tmp_path)
    with path.open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError, match="指纹"):
        verify(file,tmp_path)
