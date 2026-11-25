"""Read the active KuaiRand benchmark and download its immutable evidence."""
import json

from fastapi import HTTPException, Path, Request
from fastapi.responses import Response
from sqlalchemy import select

from . import kuairand_benchmark as benchmark, kuairand_comparison, kuairand_history, kuairand_report, kuairand_shuffle, pipeline, storage


def register_routes(application):
    @application.get("/api/research/kuairand")
    def status(request: Request):
        engine = request.app.state.engine
        dataset = storage.get_dataset(engine, storage.KUAIRAND_DATASET_ID)
        if not dataset or dataset["status"] != "ready":
            return {"available": False, "reason": "快手数据尚未导入当前工作台。"}
        with engine.connect() as conn:
            registered = conn.execute(select(storage.versions.c.manifest).where(
                storage.versions.c.dataset_id == dataset["id"], storage.versions.c.version == dataset["version"])).scalar()
        eligible = []
        for path in benchmark.root().glob("kr1-*/manifest.json"):
            try:
                header = json.loads(path.read_bytes())
                if (registered and header.get("dataset_version") == dataset["version"]
                        and header.get("snapshot_sha256") == registered["snapshot_sha256"]):
                    eligible.append((path.stat().st_mtime_ns, path.parent.name))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        for _, version in sorted(eligible, reverse=True):
            try:
                folder, manifest = benchmark.load(version)
                return {"available": True, "summary": {key: value for key, value in manifest.items() if key != "files"},
                        "manifest_sha256": pipeline.sha256_file(folder / "manifest.json")}
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return {"available": False, "reason": "当前快手版本暂无可核验结果。可用本地评估命令生成证据。"}

    @application.get("/api/research/kuairand/{version}/bundle")
    def download(version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$")):
        try:
            return Response(benchmark.bundle(version), media_type="application/zip",
                            headers={"Content-Disposition": f'attachment; filename="kuairand-{version}.zip"'})
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(409, "快手评估证据包不可核验。") from error

    @application.get("/api/research/kuairand/{version}/profile-shuffle")
    def profile_shuffle(version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$")):
        try:
            folder, manifest = benchmark.load(version)
            control = kuairand_shuffle.load(manifest, pipeline.sha256_file(folder / "manifest.json"))
            if control is None:
                return {"available": False}
            return {"available": True, **{key: control[key] for key in
                    ("parent_version", "dataset_version", "control_sha256", "protocol", "summary")}}
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(409, "快手偏好打乱对照凭证不可核验。") from error

    def ranking_users(version):
        try:
            return kuairand_comparison.load_users(version)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(409, "快手逐用户排名证据不可核验。") from error

    @application.get("/api/research/kuairand/{version}/ndcg-cutoffs")
    def ndcg_cutoffs(version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$")):
        try:
            manifest, rankings = kuairand_comparison.read_rankings(version)
            return kuairand_comparison.ndcg_at_cutoffs(manifest, rankings)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(409, "快手排名长度对照的冻结证据不可核验。") from error

    @application.get("/api/research/kuairand/{version}/ranking-users")
    def ranking_groups(version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$")):
        return kuairand_comparison.group_users(ranking_users(version))

    @application.get("/api/research/kuairand/{version}/ranking-users/{user_id}")
    def user_ranking(user_id: str, version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$")):
        pair = ranking_users(version).get(user_id)
        if pair is None:
            raise HTTPException(404, "该用户未纳入这次冻结实验。")
        return kuairand_comparison.comparison(*pair)

    def history_report(version):
        try:
            return kuairand_history.report(version)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(409, "快手分组结果的快照或榜单证据不可核验。") from error

    @application.get("/api/research/kuairand/{version}/history")
    def history(version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$")):
        return history_report(version)[0]

    @application.get("/api/research/kuairand/{version}/history.csv")
    def history_csv(version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$")):
        summary, records = history_report(version)
        return Response(kuairand_history.export(summary, records), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="kuairand-history-{version}.csv"'})

    @application.get("/api/research/kuairand/{version}/report")
    def research_report(version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$"), download: bool = False):
        try:
            manifest, history, _, source, ndcg, control = kuairand_report.load(version)
            document = kuairand_report.html_report(manifest, history, source, ndcg, control)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(409, "快手研究报告的实验或分组证据不可核验。") from error
        headers = {"X-Content-Type-Options": "nosniff",
                   "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="kuairand-report-{version}.html"'
        return Response(document, media_type="text/html", headers=headers)

    @application.get("/api/research/kuairand/{version}/report.zip")
    def research_report_bundle(version: str = Path(pattern=f"^{benchmark.VERSION_PATTERN}$")):
        try:
            payload = kuairand_report.bundle(version, *kuairand_report.load(version))
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(409, "快手研究报告的实验或分组证据不可核验。") from error
        return Response(payload, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="kuairand-report-{version}.zip"'})
