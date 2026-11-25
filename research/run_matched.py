"""BPR controls matching each user's duration-label positive-pair count."""
from __future__ import annotations

import argparse
import io
import json
import math
import platform
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT/'backend'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from research.duration_calibration import retained_history_diagnostics
from research.matched_labels import VARIANTS, matched_training_labels
from research.run_ablation import select_ablation
from research.run_bpr import DEFAULT_CHECKPOINTS

LABELS = {'matched_duration': '时长标签正例数匹配对照',
          'matched_combined': '联合标签正例数匹配对照'}


def execute_matched(frame, dataset, top_k, seed, variant, cancel_check=None, *,
                    configs=None, checkpoints=DEFAULT_CHECKPOINTS, progress=None):
    """Return an unpersisted shared-protocol result and replayable artifacts."""
    from app.evaluation import prepare_protocol, evaluate_rankings
    from app.recommendation import construct_result
    if variant not in VARIANTS:
        raise ValueError('Matched variant must be matched_duration or matched_combined')
    started = time.perf_counter()
    if cancel_check:
        cancel_check()
    plan = prepare_protocol(frame, dataset, top_k=top_k, seed=seed)
    if not plan.users['test']:
        raise ValueError('Matched control requires eligible test users under the unchanged raw protocol')
    mask, evidence, calibrator, selection_archive = matched_training_labels(plan.train, variant, seed)
    model, selection = select_ablation(plan, mask, seed, configs=configs, checkpoints=checkpoints,
                                      cancel_check=cancel_check, progress=progress)
    # This control matches pair counts to its target; it does not match event rows.
    selection['budget_caveat'] = ('same per-user positive-pair counts, model grid and epoch checkpoints as its target; '
                                  'validation may select a different epoch, so final optimizer updates can differ')
    validation = evaluate_rankings(plan, model, split='valid', cancel_check=cancel_check)
    test = evaluate_rankings(plan, model, split='test', cancel_check=cancel_check)
    evidence['retained_history'] = retained_history_diagnostics(plan, mask)
    evidence['optimizable_positive_pairs'] = len(model.pairs)
    evidence['optimizer_triplet_updates'] = len(model.pairs)*model.epochs
    evidence['optimizer_batch_updates'] = math.ceil(len(model.pairs)/model.config['batch_size'])*model.epochs
    training = {'implementation': 'local NumPy BPR matrix factorization; per-user positive-pair matched control',
                'matched': evidence, 'selection': selection, 'training_positive_pairs': len(model.pairs),
                'negative_sampling': 'uniform train-exposure catalog draws excluding all user train exposures',
                'negative_label_caveat': 'unobserved candidates are a learning assumption, not verified dislikes',
                'training_loss_by_epoch': model.losses,
                'history_policy': 'all train exposures remain seen; evaluation users and targets remain raw and fixed',
                'environment': {'python': platform.python_version(), 'numpy': np.__version__}}
    result = construct_result(plan, dataset, 'bpr', seed, started, validation, test, training_config=training,
        logs=[f'正例数量匹配对照：{LABELS[variant]}；逐用户匹配不同用户/视频正例对数量。',
              '保留明确已知的必要正反馈，其余从训练正例池按固定种子的SHA256顺序选择。',
              '标签选择不读取验证或测试；模型参数和轮数只按验证成绩选择，测试最终仅评估一次。',
              '相同种子同时控制标签抽选与训练，三个配对实现不足以单独估计随机标签方差；来源仍待核验。'])
    # Both flags ensure legacy raw-control discovery excludes these experiments.
    result['config']['ablation_variant'] = variant
    result['config']['matched_variant'] = variant
    result['config']['train_positive_rows_scope'] = 'raw fixed evaluation relevance; actual labels are training_positive_rows'
    result['config']['training_positive_rows'] = int(mask.sum())
    result['config']['training_positive_pairs'] = len(model.pairs)
    result['name'] = f'BPR-MF · {LABELS[variant]} · Top {top_k}'
    archive = io.BytesIO()
    np.savez_compressed(archive, users=np.asarray(model.users), items=np.asarray(model.catalog),
                        **model.state(), epochs=np.asarray(model.epochs), losses=np.asarray(model.losses))
    result['_model_artifacts'] = {'model.npz': archive.getvalue(), 'selection.npz': selection_archive,
                                  'calibration.npz': calibrator.archive()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variant', choices=VARIANTS, required=True)
    parser.add_argument('--dataset-id', choices=['shortvideo', 'vk_lsvd'], default='shortvideo')
    parser.add_argument('--top-k', type=int, default=10, choices=[5, 10, 20])
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--persist', action='store_true')
    args = parser.parse_args()
    from app import pipeline, storage
    from app.recommendation import persist_result
    engine = storage.make_engine()
    try:
        dataset = storage.get_dataset(engine, args.dataset_id)
        current = next((item for item in pipeline.list_versions(engine, args.dataset_id)
                        if item['version'] == dataset['version']), None)
        if current is None:
            raise ValueError('Current dataset has no immutable snapshot evidence')
        dataset['snapshot_sha256'] = current['snapshot_sha256']
        frame = storage.read_behaviors(engine, args.dataset_id)
        result = execute_matched(frame, dataset, args.top_k, args.seed, args.variant,
                                  progress=lambda value: print(json.dumps(value), flush=True))
        public = persist_result(engine, result) if args.persist else {
            key: value for key, value in result.items() if not key.startswith('_')}
        output = args.output or ROOT/f'research/outputs/matched-{args.variant}-seed{args.seed}.json'
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(public, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf8')
        if not args.persist:
            for name, payload in result['_model_artifacts'].items():
                output.with_name(output.stem+'-'+name).write_bytes(payload)
        print(json.dumps({'status': public['status'], 'id': public['id'], 'variant': args.variant,
                          'seed': args.seed, 'metrics': public['metrics'], 'output': str(output)}, ensure_ascii=False), flush=True)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
