"""Generate rankings strictly before scoring, accounting for the entire path of each arm."""
import argparse
from datetime import datetime, timezone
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

PATHS = {"heat":["heat"], "bpr":["fit","bpr"], "blend":["heat","fit","bpr","blend"],
         "safe_heat":["heat"], "safe_blend":["heat","fit","bpr","blend"]}


def order(plan, index):
    keys = plan["policies"]
    return keys[index:] + keys[:index]


def batch(initial, frame, end, authors, plan, seed, index):
    clock = {}
    def timed(name, fn):
        start = perf_counter_ns()
        result = fn()
        clock[name] = perf_counter_ns() - start
        return result

    seen, catalog = timed("prepare", lambda:fd.prepare(frame,end))
    users, depth = initial.users, plan["depth"]

    def heat():
        return fd.heat_lists(frame,end,seen,catalog,users,depth)

    def retrieve():
        model = timed("fit", lambda:refit(frame,end,seed,plan))
        fd.require(model.catalog == catalog and model.seen == seen, "拟合目录或已见记录不一致。")
        return timed("bpr", lambda:{u:model.rank(u,depth) for u in users})

    if index % 2:
        b = retrieve()
        h = timed("heat",heat)
    else:
        h = timed("heat",heat)
        b = retrieve()
    blend = timed("blend",lambda:{u:fd.fuse(h[u],b[u],plan["heat_weight"],plan["offset"],depth) for u in users})
    source = dict(heat=h,bpr=b,blend=blend,safe_heat=h,safe_blend=blend)
    def select(name):
        pool = source[name]
        if name.startswith("safe_"):
            return fd.allocate(pool, authors, plan)
        return {u:vs[:plan["top_k"]] for u,vs in pool.items()}

    sequence = order(plan,index)
    lists = {name:timed("out_"+name,lambda:select(name)) for name in sequence}
    hashes = {k:fd.evaluation.digest(v) for k,v in lists.items()}
    return lists, dict(ns=clock, order=sequence, bpr_first=bool(index%2), rankings=hashes)


def generate(initial, source, plan, output=None):
    windows = []
    for span in plan["windows"]:
        end = span[0]-1
        frame = history(initial,source,end)
        authors = fd.author_map(source, frame.video_id.unique())
        tables, hashes, runs = {}, {}, []
        for seed in plan["seeds"]:
            print("fit",end,seed,flush=True)
            tables[str(seed)], run = batch(initial,frame,end,authors,plan,seed,0)
            hashes[str(seed)] = run["rankings"]
            if seed == plan["timing"]["seed"]:
                runs.append(run)
        if not output:
            yield tables
            continue
        write(output / f"lists-{end}.json", tables)
        for index in range(1,plan["timing"]["repeats"]+1):
            print("measure",end,index,flush=True)
            _, run = batch(initial,frame,end,authors,plan,plan["timing"]["seed"],index)
            fd.require(run["rankings"] == runs[0]["rankings"], "计时榜单与评分榜单不同。")
            runs.append(run)
        windows.append(dict(weeks=span,rankings=hashes,runs=runs))
    if output:
        write(output / "timings.json", dict(windows=windows,environment=environment(),
                                           measured_at=datetime.now(timezone.utc).isoformat()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--source",type=Path,default=fd.vk.vk_ingestion.default_source_root())
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    plan = fd.locked_plan()
    args.output.mkdir(parents=True,exist_ok=False)
    with threadpoolctl.threadpool_limits(limits=1):
        environment()
        initial, sample = fd.cohort(args.data,args.source,plan)
        print(sample,flush=True)
        write(args.output / "sample.json",sample)
        list(generate(initial,args.source,plan,args.output))
        fd.vk.verify_inputs(args.data,args.source,plan)
        print("verified",flush=True)


if __name__ == "__main__":
    main()
