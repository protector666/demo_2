"""Measure change in paired model differences with one fixed list per model and person."""
from math import fsum
from types import SimpleNamespace

from app import evaluation
from app.ranking_diagnostics import require
from research.weekly_data import read_weeks, targets_for


def mean(values):
    return fsum(values) / len(values) if values else None


def estimate(values, plan):
    spec = plan["interval"]
    ci = None
    if len(values) >= spec["minimum_users"] and len(set(values)) > 1:
        ci = evaluation.bootstrap_interval(values, spec["samples"], spec["seed"])
    return dict(delta=mean(values), interval=ci)


def check_lists(history, lists, receipt, plan):
    require(set(lists) == {"popularity", *map(str, plan["seeds"])} and
            receipt["rankings"] == {k:evaluation.digest(v) for k,v in lists.items()}, "冻结榜单指纹不符。")
    expected = set(history.users)
    catalog = set(history.catalog)
    for ranking in lists.values():
        require(set(ranking) == expected, "榜单人群不一致。")
        for u, items in ranking.items():
            require(len(items) == min(plan["top_k"], len(catalog) - len(history.seen[u]))
                    and len(items) == len(set(items)) and set(items) <= catalog
                    and not history.seen[u].intersection(items), "目录或已见过滤错误。")


def score(history, targets, lists, plan, info):
    users = sorted(targets)
    protocol = SimpleNamespace(users={"test":users}, seen=history.seen, catalog=history.catalog,
        targets={"test":targets}, target_times={"test":{u:None for u in users}},
        protocol={"top_k":plan["top_k"], "counts":{"test":info["flow"]}}, fingerprint=info["fingerprint"])

    class Frozen:
        def __init__(self, name):
            self.rows = lists[name]

        def rank(self, user, k):
            return self.rows[user]

    by_model = {}
    for name in lists:
        rows = evaluation.evaluate_rankings(protocol, Frozen(name), bootstrap_samples=0)["per_user"]
        by_model[name] = {row["user_id"]: row for row in rows}
    result = {}
    for u in users:
        a = by_model["popularity"][u]
        b = [by_model[str(s)][u] for s in plan["seeds"]]
        result[u] = dict(base=a["ndcg"], trial=mean([r["ndcg"] for r in b]),
                        delta=mean([r["ndcg"]-a["ndcg"] for r in b]),
                        recall=mean([r["recall"]-a["recall"] for r in b]),
                        seeds=[r["ndcg"]-a["ndcg"] for r in b],
                        neither=not a["hit_count"] and not any(r["hit_count"] for r in b),
                        targets=a["target_count"])
    return result


def summarize(records, users, plan):
    rows = [records[u] for u in users]
    diffs = [r["delta"] for r in rows]
    return dict(users=len(rows), targets=sum(r["targets"] for r in rows),
                base=mean([r["base"] for r in rows]), trial=mean([r["trial"] for r in rows]),
                **estimate(diffs, plan), recall=mean([r["recall"] for r in rows]),
                neither=sum(r["neither"] for r in rows), gained=sum(d>0 for d in diffs),
                lost=sum(d<0 for d in diffs), tied=sum(d==0 for d in diffs),
                seeds=[mean([r["seeds"][i] for r in rows]) for i in range(len(plan["seeds"]))])


def panel(records, users, plan):
    ids = sorted(users)
    require(len(ids) == len(set(ids)) and len(records) == len(plan["windows"])
            and all(set(ids) <= set(r) for r in records), "跨周配对用户不匹配。")
    changes = [records[-1][u]["delta"] - records[0][u]["delta"] for u in ids]
    return dict(users=len(ids), users_sha256=evaluation.digest(ids), change=estimate(changes, plan),
                windows=[summarize(r, ids, plan) for r in records])


def analyze(history, records, plan):
    common = set.intersection(*(set(r) for r in records))
    groups = []
    for lo, hi in plan["bands"]:
        group = [u for u in common if lo <= len(history.positives[u]) and
                 (hi is None or len(history.positives[u]) <= hi)]
        groups.append(dict(minimum=lo, maximum=hi, **panel(records, group, plan)))
    require(sum(g["users"] for g in groups) == len(common), "历史活跃度分组人数不闭合。")
    return dict(panel=panel(records, common, plan), bands=groups,
                eligible=[summarize(r, sorted(r), plan) for r in records])


def evaluate(history, receipt, lists, plan, source):
    check_lists(history, lists, receipt, plan)
    records, windows = [], []
    for span in plan["windows"]:
        frame = read_weeks(source, span, set(history.seen))
        targets, flow = targets_for(history, frame, span)
        info = dict(weeks=span, flow=flow, targets_sha256=evaluation.digest(targets),
                    users_sha256=evaluation.digest(sorted(targets)))
        info["fingerprint"] = evaluation.digest([receipt,info])
        records.append(score(history, targets, lists, plan, info))
        windows.append(info)
    return dict(plan=plan, **receipt, windows=windows, **analyze(history, records, plan))
