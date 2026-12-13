import pytest

from research.common import load_events


def test_known_like_export_and_legacy_csv(tmp_path):
    path = tmp_path / "events.csv"
    header = "user_id,pid,event_time,watch_time,duration,liked"
    path.write_text(header + ',known_fields\nu,01,1,2,4,False,"{""liked"":false}"\nu,02,2,2,4,False,"{""liked"":true}"\nu,03,3,2,4,True,"{""liked"":true}"')
    assert [e.liked for e in load_events(path)[0]] == [None, 0, 1]
    path.write_text(header + "\nu,01,1,2,4,False")
    assert load_events(path)[0][0].liked == 0
    path.write_text(header + ",known_fields\nu,01,1,2,4,False,broken")
    with pytest.raises(ValueError, match="known_fields"):
        load_events(path)
