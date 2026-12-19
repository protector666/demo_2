"""Shared public filters, validation and consistent dataset reads."""
from datetime import date
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query

from . import behavior_query, cohorts, storage

ExposurePolicy = Literal["standard", "random"]
UploadDatasetId = Literal["shortvideo", "vk_lsvd"]
DatasetId = Literal["shortvideo", "vk_lsvd", "kuairand_pure"]


def selection(engine, dataset_id, start=None, end=None, category=None, week=None, exposure_policy=None,
              *, ordered=False, sort="time", **options):
    dataset = storage.get_dataset(engine, dataset_id)
    behavior_query.validate(dataset, start, end, category, week)
    if options.get("cohort") is not None:
        options["cohort"] = cohorts.resolve(options["cohort"], dataset)
    if ordered:
        time_field = "event_time" if dataset["capabilities"].get("precise_time") else "period"
        options["order"] = time_field if sort == "time" else sort
    return dataset, dict(dataset_id=dataset_id, start=str(start) if start else None,
                         end=str(end) if end else None, category=category, week=week,
                         exposure_policy=exposure_policy, **options)


def load(request, dataset_id, *args, **options):
    with request.app.state.lock:
        engine = request.app.state.engine
        dataset, query = selection(engine, dataset_id, *args, **options)
        return dataset, storage.read_behaviors(engine, **query)


def params(dataset_id: DatasetId = "shortvideo", start: date | None = None,
           end: date | None = None, category: str | None = None, week: int | None = Query(None, ge=0, le=26),
           exposure_policy: ExposurePolicy | None = None,
           cohort: Annotated[str | None, Query(max_length=2048)] = None,
           completion_threshold: float = Query(0.9, ge=0.5, le=1)):
    if exposure_policy is not None and dataset_id != storage.KUAIRAND_DATASET_ID:
        raise HTTPException(422, "曝光方式筛选适用于快手 KuaiRand-Pure。")
    return {**({"cohort": cohort} if cohort is not None else {}), "dataset_id": dataset_id, "start": start, "end": end, "category": category, "week": week,
        "exposure_policy": exposure_policy, "completion_threshold": completion_threshold}


Filters = Annotated[dict, Depends(params)]


def row_filters(filters):
    return {k: v for k, v in filters.items() if k != "completion_threshold"}


def filtered(request, filters, **options):
    return load(request, **options, **row_filters(filters))
