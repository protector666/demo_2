"""Freeze candidate lists before evaluation. Charge shared work to every dependent policy."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter_ns

import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"backend")]
from research import retrieval_data as rd
from research.fusion_data import evaluation, require, vk
from research.refresh_timing import environment
from research.run_weekly import write

WIDE = ("catalog","positives","popularity")
PATHS = dict(local=("local_heat",),restricted=(*WIDE,"restrict"),wide=WIDE,
             author=(*WIDE,"anchors","author_index"),pairs=(*WIDE,"anchors","pair_index"),
             mixed=(*WIDE,"anchors","author_index","pair_index"))


def order(plan, i):
    arms = plan["policies"]
    return arms[i:]+arms[:i]


def batch(initial, frame, end, items, recent, authors, plan, index):
    clock = {}
    def timed(key, func):
        start = perf_counter_ns()
        result = func()
        clock[key] = perf_counter_ns()-start
        return result

    seen, local = timed("prepare",lambda:rd.fd.prepare(frame,end))
    def local_order():
        rows = frame.loc[frame.week.between(end-1,end)]
        return rd.popularity(rows.loc[vk.relevant(rows)],local)

    small = timed("local_heat",local_order)
    catalog = timed("catalog",lambda:rd.catalog(items))
    positives = timed("positives",lambda:rd.positives(recent))
    wide = timed("popularity",lambda:rd.popularity(positives,catalog))
    def restrict():
        allowed = set(local)
        return [v for v in wide if v in allowed]
    restricted = timed("restrict",restrict)
    require(len(restricted)==len(small) and catalog==authors.keys(), "候选目录不匹配。")
    seeds = timed("anchors",lambda:rd.anchors(frame,plan["anchors"]))
    by_author = timed("author_index",lambda:rd.author_index(wide,authors))
    pairs = timed("pair_index",lambda:rd.pair_index(positives,plan["anchors"],
                                                  {v for u in initial.users for v in seeds[u]}))
    sequence, tables = order(plan,index), {}
    for name in sequence:
        ranking = {"local":small,"restricted":restricted}.get(name,wide)
        pools = timed("retrieve_"+name,lambda:rd.retrieve(initial.users,seen,ranking,authors,
                                                         plan,name,seeds,by_author,pairs))
        lists = timed("allocate_"+name,lambda:rd.fd.allocate(pools,authors,plan))
        tables[name] = dict(pools=pools,lists=lists)
    return tables, dict(order=sequence,ns=clock,hashes={k:evaluation.digest(v) for k,v in tables.items()})


def generate(initial, source, plan, output=None, *, run_batch=batch):
    windows = []
    for span in plan["windows"]:
        end = span[0]-1
        frame = rd.history(initial,source,end)
        items, recent = rd.wider(source,end)
        authors = rd.fd.author_map(source,rd.catalog(items))
        print("cutoff",end,len(items),len(authors),flush=True)
        tables, warm = run_batch(initial,frame,end,items,recent,authors,plan,0)
        if output is None:
            yield tables
            continue
        with (output/f"lists-{end}.json").open("x",encoding="utf8") as f:
            json.dump(tables,f,separators=(",",":"))
        del tables
        runs = [warm]
        for i in range(1,plan["timing"]["repeats"]+1):
            print("measure",end,i,flush=True)
            tables, run = run_batch(initial,frame,end,items,recent,authors,plan,i)
            require(run["hashes"] == warm["hashes"], "轮转前后榜单不同。")
            runs.append(run)
            del tables
        windows.append(dict(weeks=span,runs=runs))
    if output:
        write(output/"timings.json",dict(windows=windows,environment=environment(),
                                         measured_at=datetime.now(timezone.utc).isoformat()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--source",type=Path,default=vk.vk_ingestion.default_source_root())
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    plan = rd.locked_plan()
    args.output.mkdir(parents=True,exist_ok=False)
    with threadpoolctl.threadpool_limits(limits=1):
        environment()
        initial, sample = rd.fd.cohort(args.data,args.source,plan,exclude_budget=True)
        print(sample,flush=True)
        write(args.output/"sample.json",sample)
        list(generate(initial,args.source,plan,args.output))
        vk.verify_inputs(args.data,args.source,plan)
        print("verified",flush=True)


if __name__ == "__main__":
    main()
