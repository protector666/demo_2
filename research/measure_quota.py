"""Measure reference and compressed indexes on the same people, heat order and clock."""
import argparse
from collections import Counter
from pathlib import Path
import sys
from time import perf_counter_ns

import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"backend")]
from research import quota_index as qi, retrieval_data as rd
from research.measure_retrieval import environment, evaluation, generate, order, require, vk, write


def batch(initial, frame, end, items, recent, authors, plan, index):
    clock = {}
    def timed(key, func):
        start = perf_counter_ns()
        result = func()
        clock[key] = perf_counter_ns()-start
        return result

    seen, local = timed("prepare",lambda:rd.fd.prepare(frame,end))
    wide = timed("catalog",lambda:rd.catalog(items))
    require(set(local)<=wide and wide==authors.keys(), "历史目录不符。")
    positives = timed("positives",lambda:rd.positives(recent))
    ranking = timed("popularity",lambda:rd.popularity(positives,wide))
    seeds = timed("anchors",lambda:rd.anchors(frame,plan["anchors"]))
    by_author = timed("author_index",lambda:rd.author_index(ranking,authors))
    needed = timed("needed",lambda:{v for u in initial.users for v in seeds[u]})
    builders = dict(legacy=lambda:rd.pair_index(positives,plan["anchors"],needed),
                    compact=lambda:qi.PairIndex(positives,plan["anchors"],needed,ranking))
    sequence = list(builders)[::(-1 if index%2 else 1)]
    indices = {k:timed(k,builders[k]) for k in sequence}
    tables, fills = {}, {}
    for name in order(plan,index):
        used = Counter(dict(H=0,A=0,P=0))
        def retrieve():
            if name in ("legacy","author"):
                return rd.retrieve(initial.users,seen,ranking,authors,plan,name,seeds,
                                   by_author,indices["legacy"] if name=="legacy" else None,used)
            return qi.retrieve(initial,seen,authors,plan,name,seeds,by_author,indices["compact"],used)
        pools = timed("retrieve_"+name,retrieve)
        lists = timed("allocate_"+name,lambda:rd.fd.allocate(pools,authors,plan))
        tables[name] = dict(pools=pools,lists=lists)
        fills[name] = dict(used)
    require(tables["legacy"]==tables["balanced"] and fills["legacy"]==fills["balanced"],
            "优化改变了候选、来源或分配。")
    return tables, dict(order=order(plan,index),index_order=sequence,ns=clock,fills=fills,
                        hashes={k:evaluation.digest(v) for k,v in tables.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--source",type=Path,default=vk.vk_ingestion.default_source_root())
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    plan = qi.locked_plan()
    args.output.mkdir(parents=True,exist_ok=False)
    with threadpoolctl.threadpool_limits(limits=1):
        environment()
        initial, sample = rd.fd.cohort(args.data,args.source,plan,exclude_retrieval=True)
        print(sample,flush=True)
        write(args.output/"sample.json",sample)
        list(generate(initial,args.source,plan,args.output,run_batch=batch))
        vk.verify_inputs(args.data,args.source,plan)
        print("verified",flush=True)


if __name__ == "__main__":
    main()
