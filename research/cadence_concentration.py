"""Exploratory check after scoring. Reuse delivered lists without changing the locked study."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app.evaluation import digest
from app.ranking_diagnostics import require
from app.weekly_routes import cadence_report


def concentration(rows, expected, users, k):
    require(digest(rows) == expected and len(rows) == users and users > 0,
            "榜单指纹或出榜人数不符。")
    require(all(len(items) == len(set(items)) == k for items in rows.values()), "单人推荐条数或去重错误。")
    counts = Counter(v for items in rows.values() for v in items)
    return len(counts), sum(n for _,n in counts.most_common(k)) / (users*k)


def window_concentration(lists, w, plan, users):
    arms = {}
    for name in plan["policies"]:
        values = [concentration(lists[s][name], ranks[name], users, plan["top_k"])
                  for s, ranks in w["rankings"].items()]
        distinct, top_share = zip(*values, strict=True)
        arms[name] = dict(distinct=mean(distinct), top_share=mean(top_share))
    return dict(weeks=w["weeks"], arms=arms)


def check(directory):
    report = cadence_report()
    results = []
    for w in report["windows"]:
        path = directory / f"lists-{w['weeks'][0]-1}.json"
        lists = json.loads(path.read_bytes())
        results.append(window_concentration(lists, w, report["plan"], report["sample"]["warm"]))
    require(report["exploratory_concentration"] == results, "集中度复算不符。")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measured", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.measured), indent=2))
