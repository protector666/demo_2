"""Exact co-occurrence retrieval in heat-rank coordinates with contiguous neighbour rows."""
import json
import numpy as np

from research import retrieval_data as rd

PLAN_SHA = "19d06912c19841c8e48775a6365cf5c700b6e798efdca3298c8538687abe6008"


def locked_plan():
    path = rd.fd.ROOT/"docs/quota-plan.json"
    rd.fd.require(rd.fd.pipeline.sha256_file(path)==PLAN_SHA, "名额方案已变化。")
    return json.loads(path.read_bytes())


class PairIndex:
    """CSR rows for requested anchors only. Each edge counts distinct users."""
    def __init__(self, rows, limit, needed, order):
        self.order = order
        self.rank = {v:i for i,v in enumerate(order)}
        n = len(order)
        selected = rd.latest(rows,limit)
        users = selected.user_id.to_numpy()
        ids = np.fromiter(map(self.rank.__getitem__,selected.video_id),dtype=np.int64)
        active = np.zeros(n,dtype=bool)
        active[[self.rank[v] for v in needed]] = True
        edges = []
        for gap in range(1,limit):
            same = users[:-gap]==users[gap:]
            for a,b in ((ids[:-gap],ids[gap:]),(ids[gap:],ids[:-gap])):
                mask = same & active[a]
                edges.append(a[mask]*n+b[mask])
        codes, self.weights = np.unique(np.concatenate(edges),return_counts=True)
        self.offset = np.searchsorted(codes,np.arange(n+1,dtype=np.int64)*n)
        self.items = codes % n

    def related(self, anchors, depth, scratch):
        pieces, weights = [], []
        for item in anchors:
            i = self.rank[item]
            start,end = self.offset[i:i+2]
            if end>start:
                pieces.append(self.items[start:end])
                weights.append(self.weights[start:end])
        if not pieces:
            return []
        items = np.concatenate(pieces)
        np.add.at(scratch,items,np.concatenate(weights))
        candidates = np.unique(items)
        # Higher co-count first, then earlier position in the unique heat order.
        keys = candidates-scratch[candidates]*len(self.order)
        scratch[candidates] = 0
        if len(keys)>depth:
            keys = np.partition(keys,depth-1)[:depth]
        return [self.order[i] for i in (np.sort(keys)%len(self.order)).tolist()]


def retrieve(initial, seen, authors, plan, name, seeds, by_author, index, fills):
    pattern = plan["schedules"][name]
    scratch = np.zeros(len(index.order),dtype=np.int64)
    pools = {}
    for u in initial.users:
        ids = {authors[v] for v in seeds[u]}
        author = sorted((v for a in ids for v in by_author[a]),key=index.rank.__getitem__)
        # Before any of 200 slots at most 199 earlier choices and all seen items can block a row.
        related = index.related(seeds[u],plan["depth"]+len(seen[u]),scratch)
        pools[u] = rd.interleave(index.order,author,related,seen[u],pattern,plan["depth"],fills)
    return pools
