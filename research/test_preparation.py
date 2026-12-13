"""Run with: python -m unittest discover -s research -p test_*.py"""
import csv
import tempfile
import unittest
from pathlib import Path

if __package__:
    from .common import Event, build_past_features, chronological_split, load_events
    from .recbole_data import prepare_benchmark
else:
    from common import Event, build_past_features, chronological_split, load_events
    from recbole_data import prepare_benchmark


class ChronologyTests(unittest.TestCase):
    def test_same_timestamp_feedback_cannot_leak_into_features(self):
        first = Event("u", "a", 1, 10, 20, liked=1)
        same = Event("u", "b", 1, 0, 20, liked=0)
        later = Event("u", "c", 2, 8, 20, liked=1)
        parts = {"train": [first, same, later], "valid": [Event("u", "a", 3, 0, 20, liked=0)],
                 "test": [Event("u", "a", 4, 0, 20, liked=0)]}
        prepared, _ = build_past_features(parts)
        self.assertEqual(prepared["train"]["x"][0][2], 0)
        self.assertEqual(prepared["train"]["x"][1][2], 0)
        self.assertAlmostEqual(prepared["train"]["x"][2][3], .5)
        # Validation feedback is not incorporated into test features.
        self.assertEqual(prepared["valid"]["x"][0], prepared["test"]["x"][0])

    def test_future_feedback_does_not_change_earlier_features(self):
        train = [Event("u", "a", 1, 10, 20), Event("u", "b", 2, 0, 20)]
        parts = {"train": train, "valid": [Event("u", "a", 3, 0, 20)], "test": [Event("u", "b", 4, 0, 20)]}
        before, _ = build_past_features(parts)
        parts["train"][1] = Event("u", "b", 2, 200, 20)
        after, _ = build_past_features(parts)
        self.assertEqual(before["train"]["x"], after["train"]["x"])
        self.assertNotEqual(before["valid"]["x"], after["valid"]["x"])

    def test_split_keeps_ties_together(self):
        events = [Event("u", str(i), time, 10, 20) for i, time in enumerate([1, 1, 2, 2, 3, 3])]
        parts, _ = chronological_split(events)
        self.assertEqual({e.time for e in parts["train"]}, {1})
        self.assertEqual({e.time for e in parts["valid"]}, {2})
        self.assertEqual({e.time for e in parts["test"]}, {3})

    def test_export_event_time_takes_priority_over_period_and_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data.csv"
            path.write_text("user_id,video_id,event_time,period,watch_time,duration,liked\nu,a,123,2022-01-01,5,10,true\nu,a,123,2022-01-01,5,10,true\n", encoding="utf-8")
            events, provenance = load_events(path)
            self.assertEqual(events[0].time, 123)
            self.assertEqual(provenance["duplicate_rows_removed"], 1)
            self.assertEqual(len(events), 1)

    def test_recbole_benchmark_targets_are_warm_novel_and_histories_are_train_only(self):
        # Four users share a training catalog; later holdout items are known via other users.
        events = []
        for time in range(1, 21):
            user = "u" if time % 2 else "v"
            item = ["a", "b", "c", "d", "e"][((time - 1) // 2) % 5]
            events.append(Event(user, item, time, 10, 20))
        # Specific last training and holdout records, with catalog supplied by a third user.
        events = [Event("u", "a", 1, 10, 20), Event("u", "b", 2, 10, 20),
                  Event("v", "c", 3, 10, 20), Event("v", "d", 4, 10, 20),
                  Event("v", "e", 5, 10, 20), Event("u", "a", 6, 10, 20),
                  Event("v", "c", 7, 10, 20), Event("u", "c", 8, 10, 20),
                  Event("u", "e", 9, 10, 20), Event("u", "d", 10, 10, 20)]
        with tempfile.TemporaryDirectory() as folder:
            prepared = prepare_benchmark(events, "SASRec", Path(folder), "sample")
            valid = prepared["selected"]["valid"][0]
            test = prepared["selected"]["test"][0]
            self.assertEqual(valid[0].video_id, "c")
            self.assertEqual(test[0].video_id, "e")
            self.assertEqual(valid[1], ["a", "b"])
            self.assertEqual(test[1], ["a", "b"])
            self.assertIn("c", prepared["masks"]["test"]["u"])
            with (Path(folder) / "sample.train.inter").open(encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream, delimiter="\t"))
            self.assertTrue(all(row["item_id_list:token_seq"] for row in rows))

    def test_source_metadata_is_uniform_and_synthetic_time_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data.csv"
            header = "user_id,video_id,event_time,watch_time,duration,dataset_id,meta_dataset_version,meta_precise_time\n"
            row = "u,a,123,5,10,shortvideo,v1,true\n"
            path.write_text(header + row, encoding="utf-8")
            _, provenance = load_events(path)
            self.assertEqual(provenance["dataset_id"], "shortvideo")
            self.assertEqual(provenance["dataset_version"], "v1")
            path.write_text(header + row + row.replace("v1", "v2"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "混合"):
                load_events(path)
            path.write_text(header + row.replace("true", "false"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "精确时间"):
                load_events(path)


if __name__ == "__main__":
    unittest.main()
