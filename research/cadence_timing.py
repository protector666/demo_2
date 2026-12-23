"""Cost of five complete prediction batches, including only scheduled refits."""
from statistics import median
from time import perf_counter_ns

from research.cadence_data import checkpoint, evaluation, prepare, refit, require, serve


def order(plan, end, index):
    keys = list(plan["policies"])
    shift = (end // 2 + max(index - 1, 0)) % len(keys)
    return keys[shift:] + keys[:shift]


def batch(initial, frame, end, models, seed, plan, index):
    start = perf_counter_ns()
    prepared = prepare(frame, end, initial.catalog)
    prep = perf_counter_ns() - start
    start = perf_counter_ns()
    model = refit(frame, end, seed, plan)
    fit = perf_counter_ns() - start
    outputs, ranks = {}, {}
    sequence = order(plan, end, index)
    for policy in sequence:
        key = checkpoint(plan, policy, end)
        selected = model if key == end else models[key]
        start = perf_counter_ns()
        outputs[policy] = serve(initial, selected, prepared, plan)
        ranks[policy] = perf_counter_ns() - start
    run = dict(order=sequence, preparation_ns=prep, refit_ns=fit, rank_ns=ranks,
               rankings={k:evaluation.digest(v) for k,v in outputs.items()})
    return outputs, model, run


def summarize(windows, plan):
    spec = plan["timing"]
    totals = {k:[] for k in plan["policies"]}
    require([w["weeks"] for w in windows] == plan["windows"], "窗口与计划不符。")
    for w in windows:
        end = w["weeks"][0] - 1
        require(len(w["runs"]) == spec["repeats"] + 1, "计时轮次不符。")
        for i, run in enumerate(w["runs"]):
            require(run["order"] == order(plan, end, i) and set(run["rank_ns"]) == set(totals) and
                    run["rankings"] == w["rankings"][str(spec["seed"])], "计时顺序或榜单不匹配。")
            require(all(type(v) is int and v > 0 for v in
                        [run["preparation_ns"], run["refit_ns"], *run["rank_ns"].values()]), "计时原值无效。")
        for k, schedule in plan["policies"].items():
            times = [dict(preparation=r["preparation_ns"], refit=r["refit_ns"] if end in schedule else 0,
                          rank=r["rank_ns"][k]) for r in w["runs"][1:]]
            totals[k].append(times)

    summary = {}
    for k, rows in totals.items():
        phases = {phase:[sum(run[phase] for run in runs) for runs in zip(*rows, strict=True)]
                  for phase in ("preparation", "refit", "rank")}
        sums = [sum(parts)/1e6 for parts in zip(*phases.values(), strict=True)]
        summary[k] = dict(passes_ms=sums, median_ms=median(sums), min_ms=min(sums), max_ms=max(sums),
                          phases_ms={name:median(times)/1e6 for name,times in phases.items()},
                          windows_ms=[median(sum(r.values()) for r in runs)/1e6 for runs in rows])
    return summary
