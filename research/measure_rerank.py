"""Measure independent scheduled retrieval and fixed-pool promotions before opening targets."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter_ns

import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"backend")]
from research import quota_index as qi, retrieval_data as rd
from research.measure_retrieval import environment, evaluation, generate, order, require, vk, write

PLAN_SHA = "baecf2b116ce1f27d3941e9ae47e3f114cb3317a88b0bd024485953dfd23f5c1"


def locked_plan():
    path = ROOT/"docs/rerank-plan.json"
    require(rd.fd.pipeline.sha256_file(path)==PLAN_SHA, "重排协议不符。")
    return json.loads(path.read_bytes())


def promoted_index(row, local, authors, seeds):
    known = {authors[v] for v in seeds}
    fallback = None
    for i in range(10,min(50,len(row))):
        v = row[i]
        if v not in local:
            if authors[v] in known:
                return i
            if fallback is None:
                fallback = i
    return fallback


def rerank(pools, local, authors, seeds):
    result = {}
    for u,row in pools.items():
        i = promoted_index(row,local,authors,seeds[u])
        out = row.copy()
        if i is not None:
            out.insert(2,out.pop(i))
        result[u] = out
    return result


def batch(initial, frame, end, items, recent, authors, plan, index, *, transform=None):
    ns = {}
    def timed(key, func):
        start = perf_counter_ns()
        value = func()
        ns[key] = perf_counter_ns()-start
        return value

    seen, local = timed("prepare",lambda:rd.fd.prepare(frame,end))
    wide = timed("catalog",lambda:rd.catalog(items))
    require(set(local)<=wide and wide==authors.keys(), "历史目录不符。")
    positives = timed("positives",lambda:rd.positives(recent))
    heat = timed("heat",lambda:rd.popularity(positives,wide))
    seeds = timed("anchors",lambda:rd.anchors(frame,plan["anchors"]))
    by_author = timed("authors",lambda:rd.author_index(heat,authors))
    def build():
        needed = {v for u in initial.users for v in seeds[u]}
        return qi.PairIndex(positives,plan["anchors"],needed,heat)
    pairs = timed("pairs",build)
    sequence = order(plan,index)
    raw, fills, tables = {}, {}, {}
    for k in sequence:
        if k in plan["schedules"]:
            used = Counter(dict(H=0,A=0,P=0))
            raw[k] = timed("retrieve_"+k,lambda:qi.retrieve(
                initial,seen,authors,plan,k,seeds,by_author,pairs,used))
            fills[k] = dict(used)
    for k in sequence:
        if k in plan["parents"]:
            base = raw[plan["parents"][k]]
            def move():
                if transform is None:
                    return rerank(base,set(local),authors,seeds)
                return transform(base,set(local),authors,seeds,pairs,plan,k)
            pools = timed("rerank_"+k,move)
        else:
            pools = raw[k]
        lists = timed("allocate_"+k,lambda:rd.fd.allocate(pools,authors,plan))
        tables[k] = dict(pools=pools,lists=lists)
    return tables, dict(order=sequence,ns=ns,fills=fills,
                        hashes={k:evaluation.digest(v) for k,v in tables.items()})


def measure(data, source, output, plan, run_batch, **exclude):
    output.mkdir(parents=True,exist_ok=False)
    with threadpoolctl.threadpool_limits(limits=1):
        environment()
        initial, sample = rd.fd.cohort(data,source,plan,**exclude)
        print(sample,flush=True)
        write(output/"sample.json",sample)
        list(generate(initial,source,plan,output,run_batch=run_batch))
        vk.verify_inputs(data,source,plan)
        print("verified",flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--source",type=Path,default=vk.vk_ingestion.default_source_root())
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    measure(args.data,args.source,args.output,locked_plan(),batch,exclude_quota=True)


if __name__ == "__main__":
    main()
