"""Historical VK catalog and deterministic retrieval channels. No future rows enter a batch."""
from collections import Counter, defaultdict
import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from research import fusion_data as fd
from research.cadence_data import history

PLAN_SHA = "d2f963ab3c96dab57895d6394ef9f6fcc550cdff49e5d185888869b55eb82b46"


def locked_plan():
    path = fd.ROOT / "docs/retrieval-plan.json"
    fd.require(fd.pipeline.sha256_file(path) == PLAN_SHA, "召回协议发生变化。")
    return json.loads(path.read_bytes())


def wider(source, end):
    fd.require(1 <= end <= 24, "仅使用官方训练周。")
    root = source / fd.vk.vk_ingestion.PREFIX / "train"
    items, recent = [], []
    for i in range(end+1):
        fields = ["item_id"]
        if i >= end-1:
            fields.extend(["user_id","timespent","like"])
        frame = pq.ParquetFile(root/f"week_{i:02d}.parquet").read(columns=fields,use_threads=False).to_pandas()
        fd.require(not frame.item_id.isna().any(), "目录 ID 缺失。")
        items.append(frame.item_id.to_numpy())
        if i >= end-1:
            fd.require(not frame[["user_id","timespent"]].isna().any().any(), "近期行为缺失。")
            recent.append(frame.assign(week=i))
    return np.concatenate(items), pd.concat(recent,ignore_index=True)


def catalog(items):
    return set(map(str,np.unique(items)))


def positives(recent):
    return recent.loc[fd.vk.relevant(recent),["week","user_id","item_id"]].rename(
        columns={"item_id":"video_id"}).assign(video_id=lambda r:r.video_id.astype(str))


def popularity(rows, available):
    counts = rows.groupby("video_id").user_id.nunique().to_dict()
    return sorted(available,key=lambda v:(-counts.get(v,0),v))


def latest(rows, limit):
    return (rows.sort_values(["user_id","week","video_id"],ascending=[True,False,True])
            .drop_duplicates(["user_id","video_id"]).groupby("user_id",sort=False).head(limit))


def anchors(frame, limit):
    rows = latest(frame.loc[fd.vk.relevant(frame)],limit)
    return rows.groupby("user_id").video_id.agg(list).to_dict()


def pair_index(rows, limit, needed):
    # Each within-user pair appears once at its distance in the sorted, deduplicated list.
    selected = latest(rows,limit)
    users = selected.user_id.to_numpy()
    items = selected.video_id.to_numpy(dtype=np.uint64)
    edges = []
    for gap in range(1,limit):
        same = users[:-gap] == users[gap:]
        a,b = items[:-gap][same],items[gap:][same]
        edges.append((np.minimum(a,b)<<32) | np.maximum(a,b))
    pairs, weights = np.unique(np.concatenate(edges),return_counts=True)
    index = defaultdict(dict)
    for edge,n in zip(pairs.tolist(),weights.tolist(),strict=True):
        a,b = str(edge>>32),str(edge & 0xffffffff)
        if a in needed:
            index[a][b] = n
        if b in needed:
            index[b][a] = n
    return index


def author_index(order, authors):
    index = defaultdict(list)
    for v in order:
        index[authors[v]].append(v)
    return index


def interleave(heat, author, pairs, seen, pattern, depth, fills=None):
    channels = {"H":iter(heat),"A":iter(author),"P":iter(pairs)}
    used, out = set(), []
    for i in range(depth):
        name = pattern[i%len(pattern)]
        for source in ([name,"H"] if name != "H" else ["H"]):
            for v in channels[source]:
                if v not in seen and v not in used:
                    used.add(v)
                    out.append(v)
                    if fills is not None:
                        fills[source] += 1
                    break
            if len(out)>i:
                break
        fd.require(len(out)>i, "可用候选不足。")
    return out


def retrieve(users, seen, order, authors, plan, name, seeds=None, by_author=None, pairs=None, fills=None):
    pattern = plan["schedules"].get(name,"H")
    priority = {v:i for i,v in enumerate(order)} if pattern != "H" else None
    pools = {}
    for u in users:
        author, co = [], []
        if "A" in pattern:
            ids = {authors[v] for v in seeds[u]}
            author = sorted((v for a in ids for v in by_author[a]),key=priority.__getitem__)
        if "P" in pattern:
            counts = Counter()
            for v in seeds[u]:
                counts.update(pairs.get(v,{}))
            co = sorted(counts,key=lambda v:(-counts[v],priority[v]))
        pools[u] = interleave(order,author,co,seen[u],pattern,plan["depth"],fills)
    return pools
