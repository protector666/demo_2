import io
import json
from typing import Literal

from fastapi import HTTPException, Path, Request
from fastapi.responses import Response, StreamingResponse

from . import content_benchmark as benchmark, storage


def register_routes(application):
    def supported(dataset):
        if dataset != "shortvideo":
            raise HTTPException(422, "此内容研究仅支持ShortVideo；不能套用到缺少标题/标签与精确时间的VK。")

    @application.get("/api/research/content")
    def status(request: Request, dataset_id: Literal["shortvideo", "vk_lsvd"] = "shortvideo"):
        supported(dataset_id)
        try:
            folder, manifest = benchmark.load()
        except (OSError, ValueError, KeyError):
            return {"available": False, "reason": "尚无完整可核验的内容研究；请核对独立CLI与已完成文件。"}
        dataset = storage.get_dataset(request.app.state.engine, "shortvideo")
        evidence = json.loads((folder / "evaluation.json").read_text(encoding="utf-8"))
        validation = {scope: {name: values[name + "-valid"]["metrics"] for name in ("popularity", "content")} for scope, values in evidence.items()}
        return {"available": True, "summary": {key: value for key, value in manifest.items() if key != "files"},
            "manifest_sha256": benchmark.digest(folder / "manifest.json"), "validation": validation,
            "active_dataset_version": dataset["version"] if dataset else None,
            "matches_active": bool(dataset and dataset["version"] == manifest["dataset_version"])}

    @application.get("/api/research/content/{version}/report")
    def report(version: str = Path(pattern=r"^ct1-[0-9a-f]{24}$")):
        try:
            folder, _ = benchmark.load(version)
            return Response((folder / "report.html").read_bytes(), media_type="text/html",
                headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(409, "内容研究文件不可核验。") from error

    @application.get("/api/research/content/{version}/bundle")
    def bundle(version: str = Path(pattern=r"^ct1-[0-9a-f]{24}$")):
        try:
            data = benchmark.bundle(version)
            return StreamingResponse(io.BytesIO(data), media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="content-{version}.zip"'})
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(409, "内容研究文件不可核验。") from error
