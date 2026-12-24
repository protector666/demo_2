"""Post-hoc sensitivity analysis only. Does not alter the frozen stage 26 report."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"backend")]
from research.measure_rerank import evaluation, promoted_index, qi, rd, require, vk
from research.protection import supported
from research.rerank_analysis import paired_hits
from research.retrieval_analysis import score, summarize
from research.run_fusion import read


def strict_pool(row, local, authors, seeds, pairs):
    out = row.copy()
    i = promoted_index(row,local,authors,seeds)
    if i is not None:
        familiar = authors[row[i]] in {authors[v] for v in seeds}
        if supported(row[i],seeds,pairs,1 if familiar else 2):
            out.insert(8,out.pop(i))
    return out


def probe(data, source, measured):
    report = rd.fd.weekly_routes.protection_report()
    plan = dict(report["plan"],policies=["early","strict"],contrasts=[["early","strict"]])
    initial,sample = rd.fd.cohort(data,source,plan,exclude_rerank=True)
    require(sample==report["sample"], "诊断样本不符。")
    moves, losses, records = [], [], []
    def ledger(goals,local,authors,tables,plan,counts):
        def hits(k):
            return {u:set(g).intersection(tables[k]["lists"][u]) for u,g in goals.items()}
        return paired_hits(hits("early"),hits("strict"),local)
    for w in report["windows"]:
        end = w["weeks"][0]-1
        base = read(measured/f"lists-{end}.json")["early"]
        require(evaluation.digest(base)==w["runs"][0]["hashes"]["early"], "基准已变化。")
        frame = rd.history(initial,source,end)
        local = set(rd.fd.prepare(frame,end)[1])
        items,recent = rd.wider(source,end)
        authors = rd.fd.author_map(source,rd.catalog(items))
        seeds = rd.anchors(frame,plan["anchors"])
        needed = {v for u in initial.users for v in seeds[u]}
        pairs = qi.PairIndex(rd.positives(recent),plan["anchors"],needed,sorted(authors))
        pools = {u:strict_pool(row,local,authors,seeds[u],pairs) for u,row in base["pools"].items()}
        moves.append(sum(row!=base["pools"][u] for u,row in pools.items()))
        tables = dict(early=base,strict=dict(pools=pools,lists=rd.fd.allocate(pools,authors,plan)))
        receipt = dict(weeks=w["weeks"],runs=[dict(hashes={k:evaluation.digest(t) for k,t in tables.items()})])
        item,rows = score(initial,source,receipt,tables,plan,audit=ledger)
        require(all(w[k]==item[k] for k in ("targets_sha256","local_sha256","wide_sha256","authors_sha256")),
                "诊断与预设窗口不一致。")
        losses.append(item["losses"])
        records.append(rows)
    result = summarize(records,plan)
    require(result["arms"]["early"]==report["pooled"]["arms"]["early"], "基准分数不符。")
    vk.verify_inputs(data,source,plan)
    totals = {}
    for kind in ("new","local"):
        counts = Counter()
        for row in losses:
            counts.update(row[kind])
        totals[kind] = dict(counts)
    return dict(post_hoc=True,moves=moves,windows=losses,totals=totals,pooled=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--source",type=Path,default=vk.vk_ingestion.default_source_root())
    parser.add_argument("--measured",type=Path,required=True)
    print(json.dumps(probe(**vars(parser.parse_args()))))
