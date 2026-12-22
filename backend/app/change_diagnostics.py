"""Descriptive decomposition and user-paired checks for two observed windows."""
from math import fsum

from . import evaluation


def decompose(groups, windows, delta, min_sample):
    """Split the difference of weighted means using symmetric (midpoint) weights."""
    rows, fixed_a, fixed_b = [], [], []
    for group in groups:
        a, b = group["before"], group["after"]
        wa, wb = [side["denominator"] / win["denominator"]
                  for side, win in zip((a, b), windows)]
        within = mix = None
        remainder = group["contribution"]
        if wa and wb:
            weight = (wa + wb) / 2
            fixed_a.append(weight * a["value"])
            fixed_b.append(weight * b["value"])
            within = weight * (b["value"] - a["value"])
            mix = (wb - wa) * (a["value"] + b["value"]) / 2
            remainder = 0.0
        rows.append(dict(label=group["label"], before_weight=wa, after_weight=wb,
                         within=within, mix=mix, unmatched=remainder))

    active = [r for r in rows if r["before_weight"] or r["after_weight"]]
    complete = all(r["within"] is not None for r in active)
    sufficient = complete and all(g[side]["denominator"] >= min_sample
                                  for g, r in zip(groups, rows) if r["before_weight"] or r["after_weight"]
                                  for side in ("before", "after"))
    # A reversal requires every supported group to move against the aggregate.
    reversal = sufficient and len(active) >= 2 and all(r["within"] * delta < 0 for r in active)
    return dict(rows=rows, complete=complete, sufficient=sufficient, reversal=reversal,
                fixed=[fsum(fixed_a), fsum(fixed_b)] if complete else None,
                within=fsum(r["within"] or 0 for r in rows),
                mix=fsum(r["mix"] or 0 for r in rows),
                unmatched=fsum(r["unmatched"] for r in rows))


def eligible_users(part):
    return part.loc[part.eligible].groupby("user_id", sort=True).score.agg(["sum", "size"])


def paired_users(parts, metric, min_sample):
    # Include a user only if the chosen metric is defined on both sides.
    a, b = [eligible_users(part) for part in parts]
    shared = a.index.intersection(b.index, sort=True)
    n = len(shared)
    result = dict(users=[len(a), len(b)], shared=n, coverage=[n / len(x) if len(x) else None for x in (a, b)],
                  records=[], means=[], delta=None, interval=None, min_users=min_sample,
                  samples=1000, seed=evaluation.BOOTSTRAP_SEED)
    if not n:
        return result
    values = []
    for table in (a.loc[shared], b.loc[shared]):
        total, base = float(table["sum"].sum()), int(table["size"].sum())
        counts = metric == "views"
        result["records"].append(dict(numerator=total, denominator=base, rows=base,
                                      value=total if counts else total / base))
        per_user = table["sum"] if counts else table["sum"] / table["size"]
        values.append(per_user.to_numpy(dtype=float))
        result["means"].append(float(values[-1].mean()))
    difference = values[1] - values[0]
    result["delta"] = float(difference.mean())
    if n >= min_sample:
        result["interval"] = evaluation.bootstrap_interval(difference, result["samples"], result["seed"])
    return result


def diagnostics(parts, result):
    metric, minimum = result["metric"], result["rules"]["min_sample"]
    split = None if metric == "views" else decompose(result["groups"], result["windows"], result["delta"], minimum)
    support = []
    if result["group_by"] == "exposure_policy":
        for part in parts:
            days = [set(part.loc[part.eligible & part.exposure_policy.eq(p), "tick"]) for p in ("standard", "random")]
            support.append(dict(standard=len(days[0]), random=len(days[1]), shared=len(days[0] & days[1])))
    return dict(schema=1, decomposition=split, paired=paired_users(parts, metric, minimum), exposure_days=support)
