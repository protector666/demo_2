"""Compare one seed's verified full-catalog test lists without training or pooling runs."""
from math import fsum, isfinite

from .exploration_metrics import category_diversity
from .ranking_diagnostics import ACCURACY, metric_summary, paired_delta, require, score


def timing_signature(package):
    env = package.get("environment") or {}
    if not (env.get("platform") and env.get("python") and env.get("packages")):
        return None
    return {key: env[key] for key in ("platform", "python", "packages")}


def elapsed(package):
    seconds = package["experiment"].get("duration_seconds")
    if type(seconds) in (int, float) and isfinite(seconds) and seconds > 0:
        return seconds
    return None


def matrix(ref, models, packages):
    plan = ref.plan
    users = plan.users["test"]
    require(users, "当前协议没有可评估用户。")
    # A model with fewer known categories cannot quietly change its denominator.
    diversity = [{u: category_diversity(ref.catalog[v]["category"] for v in model[u]["ranking"])
                  for u in users} for model in models]
    common = [u for u in users if all(values[u] is not None for values in diversity)]
    env = timing_signature(packages[0])
    same_environment = bool(env) and all(timing_signature(p) == env for p in packages)
    rows = []
    for package, model, values in zip(packages, models, diversity, strict=True):
        experiment = package["experiment"]
        metrics = metric_summary(users, model, len(plan.catalog))
        paired = {}
        if rows:
            for key in ACCURACY:
                paired[key] = paired_delta([score(model[u], key) - score(models[0][u], key) for u in users])
        rows.append(dict(id=experiment["id"], algorithm=experiment["algorithm"],
                         variant=experiment["config"].get("ablation_variant"),
                         **metrics,
                         diversity=fsum(values[u] for u in common) / len(common) if common else None,
                         known_users=sum(v is not None for v in values.values()),
                         seconds=elapsed(package), paired=paired))
    return dict(seed=packages[0]["experiment"]["config"]["seed"], users=len(users),
                targets=plan.protocol["counts"]["test"]["target_events"], catalog=len(plan.catalog),
                candidate_sha256=plan.protocol["candidate_sha256"],
                target_user_sha256=plan.protocol["target_user_sha256"]["test"],
                snapshot_sha256=plan.protocol["source"]["snapshot_sha256"],
                diversity_users=len(common), same_environment=same_environment, rows=rows)
