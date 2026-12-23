"""Produce all five constrained rankings from history alone before scoring."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter_ns

import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from research import fusion_data as fd
from research.cadence_data import history, refit
from research.refresh_timing import environment
from research.run_weekly import write

PLAN_SHA = "2b2fbcd6cd1e4fcb2e73b2a737e30befe934337b40edc3df8d940594cc6f87a8"


def locked_plan():
    path = ROOT / "docs/budget-plan.json"
    fd.require(fd.pipeline.sha256_file(path) == PLAN_SHA, "预算方案已改变。")
    return json.loads(path.read_bytes())


def order(plan, index):
    keys = list(plan["policies"])
    return keys[index:] + keys[:index]


def retrieve(model, user, seen, depth):
    # A frozen model knows only its fit catalog. Overfetch to replace newly seen items.
    extra = len(seen - model.seen[user])
    items = [v for v in model.rank(user, depth+extra) if v not in seen][:depth]
    fd.require(len(items) == depth, "旧模型可用候选不足。")
    return items


def serve(name, initial, heat, model, seen, authors, plan):
    pool = dict(heat)
    calls = 0
    if model is not None:
        for u in initial.users:
            if name.startswith("select_") and len(initial.positives[u]) < plan["minimum_history"]:
                continue
            bpr = retrieve(model,u,seen[u],plan["depth"])
            calls += 1
            pool[u] = fd.fuse(heat[u],bpr,plan["heat_weight"],plan["offset"],plan["depth"])
    return fd.allocate(pool,authors,plan), calls


def batch(initial, frame, end, authors, plan, seed, index, frozen):
    clock = {}
    def timed(name, fn):
        start = perf_counter_ns()
        value = fn()
        clock[name] = perf_counter_ns()-start
        return value

    seen, catalog = timed("prepare",lambda:fd.prepare(frame,end))
    heat = timed("heat",lambda:fd.heat_lists(frame,end,seen,catalog,initial.users,plan["depth"]))
    current = timed("fit",lambda:refit(frame,end,seed,plan))
    fd.require(current.catalog == catalog and current.seen == seen, "当前模型目录或已见过滤不符。")
    if frozen is None:
        fd.require(end == plan["windows"][0][0]-1, "缺少冻结模型。")
        frozen = current
    rows, calls = {}, {}
    sequence = order(plan,index)
    for name in sequence:
        schedule = plan["policies"][name]
        model = (current if end in schedule else frozen) if schedule else None
        rows[name], calls[name] = timed("serve_"+name, lambda:serve(
            name,initial,heat,model,seen,authors,plan))
    hashes = {k:fd.evaluation.digest(v) for k,v in rows.items()}
    return rows, dict(ns=clock, order=sequence, calls=calls, rankings=hashes), frozen


def generate(initial, source, plan, output=None):
    windows, cache = [], {}
    spec = plan["timing"]
    for span in plan["windows"]:
        end = span[0]-1
        frame = history(initial,source,end)
        authors = fd.author_map(source,frame.video_id.unique())
        tables, hashes, runs = {}, {}, []
        for seed in plan["seeds"]:
            print("fit",end,seed,flush=True)
            tables[str(seed)], run, cache[seed] = batch(initial,frame,end,authors,plan,seed,0,cache.get(seed))
            hashes[str(seed)] = run["rankings"]
            if seed == spec["seed"]:
                runs.append(run)
        if not output:
            yield tables
            continue
        write(output/f"lists-{end}.json",tables)
        for i in range(1,spec["repeats"]+1):
            print("measure",end,i,flush=True)
            _, run, cache[-i] = batch(initial,frame,end,authors,plan,spec["seed"],i,cache.get(-i))
            fd.require(run["rankings"] == runs[0]["rankings"], "计时榜单不符。")
            runs.append(run)
        windows.append(dict(weeks=span,rankings=hashes,runs=runs))
    if output:
        write(output/"timings.json",dict(windows=windows,environment=environment(),
                                         measured_at=datetime.now(timezone.utc).isoformat()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--source",type=Path,default=fd.vk.vk_ingestion.default_source_root())
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    plan = locked_plan()
    args.output.mkdir(parents=True,exist_ok=False)
    with threadpoolctl.threadpool_limits(limits=1):
        environment()
        initial, sample = fd.cohort(args.data,args.source,plan,exclude_fusion=True)
        print(sample,flush=True)
        write(args.output/"sample.json",sample)
        list(generate(initial,args.source,plan,args.output))
        fd.vk.verify_inputs(args.data,args.source,plan)
        print("verified",flush=True)


if __name__ == "__main__":
    main()
