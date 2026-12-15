"""A bounded single-worker queue pinned to immutable dataset snapshots."""
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import select, update

from . import pipeline, recommendation, storage

TERMINAL = {'completed', 'failed', 'cancelled'}
STUDY_KINDS = {'study', 'matched_study', 'diversity_study', 'robustness_study', 'vk_benchmark'}


def now():
    return datetime.now(timezone.utc).isoformat()


def execute(engine, frame, dataset, config, cancel_check, *, progress=None):
    if not dataset.get('snapshot_sha256'):
        with engine.connect() as conn:
            manifest = conn.execute(select(storage.versions.c.manifest).where(
                storage.versions.c.dataset_id == dataset['id'], storage.versions.c.version == dataset['version'])).scalar_one()
        dataset = {**dataset, 'snapshot_sha256': manifest['snapshot_sha256']}
    if config['algorithm'] == 'bpr':
        from research.run_bpr import execute_bpr
        def checkpoint(info):
            if progress:
                progress(f"BPR 验证 · 参数组 {info['trial']}/{info['trials']} · 第 {info['epoch']} 轮")

        result = execute_bpr(frame, dataset, config['top_k'], config['seed'],
                             cancel_check=cancel_check, progress=checkpoint)
        if progress:
            progress("保存测试结果与模型凭证")
        return recommendation.persist_result(engine, result, cancel_check=cancel_check)
    return recommendation.run_experiment(engine, frame, dataset, config['algorithm'],
        config['top_k'], config['seed'], cancel_check=cancel_check, progress=progress)


class ExperimentJobs:
    def __init__(self, engine, runner=execute):
        self.engine, self.runner = engine, runner
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='pulselens-experiment')
        self.lock = threading.RLock()
        self.cancellations, self.futures = {}, {}
        self.closed = False
        # A stopped process cannot resume an in-memory optimizer safely.
        with engine.begin() as conn:
            conn.execute(update(storage.experiment_jobs).where(storage.experiment_jobs.c.status.in_(['queued', 'running'])).values(
                status='failed', finished_at=now(), error='服务已重启，未完成任务已中断；请重新提交。'))

    def get(self, job_id):
        with self.engine.connect() as conn:
            row = conn.execute(select(storage.experiment_jobs).where(storage.experiment_jobs.c.id == job_id)).mappings().first()
        if not row:
            raise ValueError('实验任务不存在。')
        result = dict(row)
        # Pinned dataset metadata remains internal; public parameters are enough.
        result['config'] = {key: value for key, value in result['config'].items() if key != 'dataset'}
        if result['config'].get('kind') in STUDY_KINDS:
            result['study_id'], result['experiment_id'] = result['experiment_id'], None
        return result

    def change(self, job_id, **fields):
        with self.engine.begin() as conn:
            conn.execute(update(storage.experiment_jobs).where(storage.experiment_jobs.c.id == job_id).values(**fields))

    def log(self, job_id, message):
        with self.lock, self.engine.begin() as conn:
            logs = conn.execute(select(storage.experiment_jobs.c.logs).where(storage.experiment_jobs.c.id == job_id)).scalar_one()
            conn.execute(update(storage.experiment_jobs).where(storage.experiment_jobs.c.id == job_id).values(logs=[*logs[-98:], message]))

    def submit(self, dataset, algorithm, top_k, seed, *, kind='experiment', submission_id=None):
        with self.lock:
            if self.closed:
                raise ValueError('服务正在停止，不能提交任务。')
            if submission_id:
                with self.engine.connect() as conn:
                    previous = conn.execute(select(storage.experiment_jobs).where(
                        storage.experiment_jobs.c.id == submission_id)).mappings().first()
                if previous:
                    config = previous["config"]
                    if (previous["dataset_id"], previous["dataset_version"], previous["algorithm"],
                        config["top_k"], config["seed"], config.get("kind")) != (
                            dataset["id"], dataset["version"], algorithm, top_k, seed, kind):
                        raise ValueError("该提交编号已用于另一组参数。")
                    return self.get(submission_id)
            for finished in [key for key, future in self.futures.items() if future.done()]:
                self.futures.pop(finished, None)
                self.cancellations.pop(finished, None)
            with self.engine.connect() as conn:
                active = conn.execute(select(storage.experiment_jobs.c.id).where(storage.experiment_jobs.c.status.in_(['queued', 'running']))).all()
            if len(active) >= 3:
                raise ValueError('最多同时保留3个待完成任务，请等待或取消已有任务。')
            # Caller holds the dataset mutation lock while this is captured.
            pipeline.preserve_current(self.engine, dataset['id'])
            manifest_path = pipeline.snapshot_directory(dataset['id'], dataset['version']) / 'manifest.json'
            manifest = json.loads(manifest_path.read_text(encoding='utf8'))
            if manifest['rows'] > 200000:
                raise ValueError('实验上限为200,000个事件。')
            job_id = submission_id or uuid.uuid4().hex
            pinned = {**dataset, 'snapshot_sha256': manifest['snapshot_sha256']}
            config = {'algorithm': algorithm, 'top_k': top_k, 'seed': seed,
                      'snapshot_sha256': manifest['snapshot_sha256'], 'dataset': pinned, 'kind': kind}
            with self.engine.begin() as conn:
                conn.execute(storage.experiment_jobs.insert().values(id=job_id, dataset_id=dataset['id'],
                    dataset_version=dataset['version'], algorithm=algorithm, config=config, status='queued',
                    created_at=now(), started_at=None, finished_at=None, experiment_id=None,
                    cancel_requested=False, error=None, logs=['任务已排队；数据版本和快照指纹已固定。']))
            self.cancellations[job_id] = threading.Event()
            try:
                self.futures[job_id] = self.pool.submit(self.work, job_id, config)
            except RuntimeError as exc:
                self.cancellations.pop(job_id, None)
                self.change(job_id, status="failed", finished_at=now(), error="任务未能进入执行队列。")
                raise ValueError("任务未能进入执行队列。") from exc
            return self.get(job_id)

    def work(self, job_id, config):
        event = self.cancellations[job_id]

        def cancel_check():
            if event.is_set():
                if config.get('kind') == 'robustness_study':
                    raise InterruptedError('分组分析已取消；来源研究和历史实验保留，未发布不完整报告。')
                if config.get('kind') == 'diversity_study':
                    raise InterruptedError('重排研究已取消；原模型和历史研究保留，未发布不完整结果。')
                raise InterruptedError('研究任务已取消；已完成子实验保留，未发布完整研究结论。' if config.get('kind') in STUDY_KINDS
                    else '任务已取消，未生成完成实验。')

        try:
            cancel_check()
            self.change(job_id, status='running', started_at=now())
            self.log(job_id, '校验固定快照，随后执行冻结结果的分组诊断，不进行新训练、排序推理或测试选参。'
                if config.get('kind') == 'robustness_study' else '校验固定快照，随后执行计算、验证选择与最终测试。')
            dataset = config['dataset']
            path = pipeline.snapshot_directory(dataset['id'], dataset['version']) / 'data.csv'
            if pipeline.sha256_file(path) != config['snapshot_sha256']:
                raise ValueError('任务固定快照的指纹校验失败。')
            frame = pipeline.deserialize(pd.read_csv(path, dtype=str, keep_default_na=False))
            cancel_check()
            if config.get('kind') in STUDY_KINDS:
                from . import ablation_study, matched_study, diversity_study, robustness_study, vk_benchmark
                runners = {'study': ablation_study.run_study, 'matched_study': matched_study.run_study,
                           'diversity_study': diversity_study.run_study, 'robustness_study': robustness_study.run_study,
                           'vk_benchmark': vk_benchmark.run_study}
                result = runners[config['kind']](self.engine, frame, dataset, config['top_k'], cancel_check=cancel_check,
                    progress=lambda message: self.log(job_id, message))
            elif self.runner is execute:
                self.log(job_id, "快照已核验，构建冻结时间划分与目标集合")
                result = execute(self.engine, frame, dataset, config, cancel_check,
                                 progress=lambda message: self.log(job_id, message))
            else:
                result = self.runner(self.engine, frame, dataset, config, cancel_check)
            self.change(job_id, status='completed', experiment_id=result['id'], finished_at=now())
            self.log(job_id, '真实计算与不可变凭证已保存，任务完成。')
        except InterruptedError as exc:
            self.change(job_id, status='cancelled', finished_at=now(), error=str(exc))
            self.log(job_id, '任务已在计算检查点停止。')
        except Exception as exc:
            self.change(job_id, status='failed', finished_at=now(), error=str(exc)[:1000])
            self.log(job_id, '任务失败；未将失败状态写成完成成绩。')

    def cancel(self, job_id):
        with self.lock:
            job = self.get(job_id)
            if job['status'] in TERMINAL:
                return job
            event = self.cancellations.get(job_id)
            if not event:
                raise ValueError('任务不属于当前服务实例，请刷新任务状态。')
            event.set()
            self.change(job_id, cancel_requested=True)
            future = self.futures[job_id]
            if future.cancel():
                self.change(job_id, status='cancelled', finished_at=now(), error='排队任务已取消。')
            self.log(job_id, '已请求取消；运行中任务会在下一个计算检查点停止。')
            return self.get(job_id)

    def close(self):
        with self.lock:
            self.closed = True
            for event in self.cancellations.values():
                event.set()
        self.pool.shutdown(wait=True, cancel_futures=False)
