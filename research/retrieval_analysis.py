"""Separate prior visibility, current candidate reach and delivered quality."""
from collections import Counter, defaultdict
from statistics import median
from types import SimpleNamespace

from research import retrieval_data as rd
from research.fusion_analysis import exposure
from research.fusion_data import evaluation, require, vk
from research.measure_retrieval import PATHS, order
from research.weekly_analysis import estimate, mean

METRICS = ("reach","recall200","recall","ndcg")


def timing(windows, plan):
    spec = plan["timing"]
    require([w["weeks"] for w in windows] == plan["windows"], "计时窗口不全。")
    traces = {k:("prepare",*path,"retrieve_"+k,"allocate_"+k) for k,path in PATHS.items()}
    required = set().union(*traces.values())
    totals = {k:[0]*spec["repeats"] for k in PATHS}
    for w in windows:
        require(len(w["runs"]) == spec["repeats"]+1, "计时轮次不符。")
        for i,r in enumerate(w["runs"]):
            ns = r["ns"]
            require(r["order"] == order(plan,i) and set(r["hashes"]) == set(PATHS)
                    and r["hashes"] == w["runs"][0]["hashes"] and set(ns) == required
                    and all(type(v) is int and v>0 for v in ns.values()), "计时或候选摘要不符。")
            if i:
                for k,path in traces.items():
                    totals[k][i-1] += sum(ns[m] for m in path)
    return {k:dict(passes_ms=[n/1e6 for n in row],median_ms=median(row)/1e6)
            for k,row in totals.items()}


def partition(goals, local, wide):
    return Counter(local=len(goals & local), expanded=len((goals-local) & wide), unseen=len(goals-wide))


def visibility(data, source, previous):
    # Select old misses from the pinned rankings, never from new policy outcomes.
    from research.measure_fusion import generate
    from research.run_fusion import read
    report = rd.fd.weekly_routes.fusion_report()
    audit = rd.fd.weekly_routes.budget_report()["attribution"]
    plan = report["plan"]
    initial, sample = rd.fd.cohort(data,source,plan)
    require(sample == report["sample"], "原样本不符。")
    tables = ((read(previous/f"lists-{w[0]-1}.json") for w in plan["windows"]) if previous
              else generate(initial,source,plan))
    all_users, hits, history = set(), set(), []
    for w, table in zip(report["windows"],tables,strict=True):
        span = w["weeks"]
        end = span[0]-1
        seen, local = rd.fd.prepare(rd.history(initial,source,end),end)
        wide = rd.catalog(rd.wider(source,end)[0])
        goals,_ = rd.fd.prior.future_targets(vk.read_weeks(source,span,set(seen)),span,initial.users,seen)
        hashes = {s:{k:evaluation.digest(rows) for k,rows in arms.items()} for s,arms in table.items()}
        require(hashes == w["rankings"] and evaluation.digest(goals)==w["targets_sha256"]
                and evaluation.digest(local)==w["catalog_sha256"] and set(local)<=wide, "原目标或榜单不符。")
        all_users.update(goals)
        for arms in table.values():
            for u,targets in goals.items():
                if set(targets).intersection(arms["safe_heat"][u]+arms["safe_blend"][u]):
                    hits.add(u)
        small = set(local)
        history.append((span,{u:partition(set(v),small,wide) for u,v in goals.items()}))
    missed = all_users-hits
    require(evaluation.digest(sorted(missed)) == audit["missed_sha256"], "双侧未命中用户不符。")
    total, windows = Counter(), []
    for span,rows in history:
        users = missed.intersection(rows)
        counts = Counter()
        for u in users:
            counts.update(rows[u])
        total.update(counts)
        windows.append(dict(weeks=span,users=len(users),**counts))
    old = audit["pooled"]["missed"]
    n = len(plan["seeds"])
    require((total["expanded"]+total["unseen"])*n == old["stages"]["outside"]
            and sum(total.values())*n == old["events"], "原目标分母无法复原。")
    return dict(users=len(missed),windows=windows,seed_count=n,**total)


def compare(rows, left, right, metric, plan):
    changes = [rows[u][right][metric]-rows[u][left][metric] for u in sorted(rows)]
    return dict(**estimate(changes,plan),gained=sum(x>0 for x in changes),
                tied=sum(x==0 for x in changes),lost=sum(x<0 for x in changes))


def summarize(records, plan):
    grouped = defaultdict(list)
    for record in records:
        for u,row in record.items():
            grouped[u].append(row)
    require(grouped, "无评分用户。")
    rows = {u:{k:{m:mean([r[k][m] for r in values]) for m in METRICS} for k in plan["policies"]}
            for u,values in grouped.items()}
    arms = {k:{m:mean([r[k][m] for r in rows.values()]) for m in METRICS} for k in plan["policies"]}
    comparisons = [dict(left=l,right=r,**{m:compare(rows,l,r,m,plan) for m in ("recall200","ndcg")})
                   for l,r in plan["contrasts"]]
    return dict(users=len(rows),users_sha256=evaluation.digest(sorted(rows)),arms=arms,comparisons=comparisons)


def score(initial, source, w, tables, plan, *, audit=None):
    end = w["weeks"][0]-1
    seen, local = rd.fd.prepare(rd.history(initial,source,end),end)
    small = set(local)
    items,_ = rd.wider(source,end)
    wide = rd.catalog(items)
    authors = rd.fd.author_map(source,wide)
    local_authors = {v:authors[v] for v in local}
    goals,flow = rd.fd.prior.future_targets(vk.read_weeks(source,w["weeks"],set(seen)),w["weeks"],initial.users,seen)
    target_sha = evaluation.digest(goals)
    require(small<=wide and {k:evaluation.digest(t) for k,t in tables.items()} == w["runs"][0]["hashes"],
            "目录或检索结果不符。")
    users = set(initial.users)
    rows, distribution, counts = defaultdict(dict), {}, {}
    for name in plan["policies"]:
        auth = local_authors if name in ("local","restricted") else authors
        pools, lists = tables[name]["pools"], tables[name]["lists"]
        require(set(pools)==users and all(len(v)==len(set(v))==plan["depth"] and
                set(v)<=auth.keys() and not seen[u].intersection(v) for u,v in pools.items())
                and rd.fd.allocate(pools,auth,plan)==lists, "前 200 或约束分配不符。")
        distribution[name] = exposure(lists,users,seen,auth,plan["top_k"],plan["cap"])
        proto = SimpleNamespace(catalog=auth,seen=seen,users={"test":sorted(goals)},targets={"test":goals},
             target_times={"test":dict.fromkeys(goals)},fingerprint=target_sha,
             protocol={"top_k":plan["top_k"],"counts":{"test":flow}})
        ranker = SimpleNamespace(rank=lambda u,k:lists[u])
        counts[name] = Counter()
        for item in evaluation.evaluate_rankings(proto,ranker,bootstrap_samples=0)["per_user"]:
            u = item["user_id"]
            targets = set(goals[u])
            reachable = sum(v in auth for v in targets)
            retrieved = len(targets.intersection(pools[u]))
            new = targets-small
            counts[name].update(reachable=reachable,retrieved=retrieved,hits=item["hit_count"],
                                new_retrieved=len(new.intersection(pools[u])),new_hits=len(new.intersection(lists[u])))
            rows[u][name] = dict(reach=reachable/len(targets),recall200=retrieved/len(targets),
                                 ndcg=item["ndcg"],recall=item["recall"])
    extra = {"losses":audit(goals,small,authors,tables,plan,counts)} if audit else {}
    return dict(weeks=w["weeks"],runs=w["runs"],flow=flow,targets_sha256=target_sha,**extra,
                local=len(local),wide=len(wide),wide_sha256=evaluation.digest(sorted(wide)),
                local_sha256=evaluation.digest(local),authors_sha256=evaluation.digest(authors),
                exposure={"deterministic":distribution},counts=counts,**summarize([rows],plan)),rows


def verdict(pair, gates, minimum):
    ci = pair["recall200"]["interval"]
    final = pair["ndcg"]["interval"]
    gain = bool(ci and ci[0]>0)
    eligible = all(gates[pair[k]]["eligible"] for k in ("left","right"))
    return dict(retrieval_gain=gain,both_eligible=eligible,
                supported=bool(gain and eligible and final and final[0]>minimum))
