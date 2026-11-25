"""Train BPR-MF with validation-only selection under the common ranking protocol."""
from __future__ import annotations

import argparse
import io
import json
import platform
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / 'backend') not in sys.path:
    sys.path.insert(0, str(ROOT / 'backend'))

from research.bpr import BPRMatrixFactorization

DEFAULT_CONFIGS = tuple({'factors': factors, 'regularization': regularization}
                        for factors in (16, 32) for regularization in (.002, .02))
DEFAULT_CHECKPOINTS = (10, 30)


def select_bpr(plan, seed, *, configs=None, checkpoints=DEFAULT_CHECKPOINTS,
               cancel_check=None, progress=None):
    from app.evaluation import evaluate_rankings, relevant
    configs = list(DEFAULT_CONFIGS if configs is None else configs)
    checkpoints = tuple(sorted(set(checkpoints)))
    if not configs or len(configs) > 8 or not checkpoints or not 1 <= checkpoints[0] <= checkpoints[-1] <= 100:
        raise ValueError('BPR search must have 1..8 configs and checkpoints within 1..100 epochs')
    if not plan.users['valid']:
        raise ValueError('BPR validation selection requires at least one eligible validation user')
    trials, best_key, best_model, best_epoch = [], None, None, None
    positives = relevant(plan.train)
    for trial_index, config in enumerate(configs):
        model = BPRMatrixFactorization(plan.train, plan.catalog, positives, seed=seed, **config)
        model.cancel_check = cancel_check
        for epoch in range(1, checkpoints[-1] + 1):
            loss = model.train_epoch(cancel_check)
            if epoch not in checkpoints:
                continue
            validation = evaluate_rankings(plan, model, split='valid', bootstrap_samples=0,
                                            cancel_check=cancel_check)
            metrics = validation['metrics']
            key = (metrics['ndcg'], metrics['recall'], -config['factors'], -epoch,
                   -config['regularization'], -trial_index)
            trials.append({'config': {**model.config, 'epochs': epoch},
                           'validation_metrics': metrics, 'training_loss': loss,
                           'training_positive_pairs': len(model.pairs)})
            if best_key is None or key > best_key:
                best_key, best_epoch = key, epoch
                # Keep the checkpoint arrays separate while this trial continues.
                best_model = (model.config.copy(), model.state(), model.losses.copy())
            if progress:
                progress({'trial': trial_index+1, 'trials': len(configs), 'epoch': epoch,
                          'validation_ndcg': metrics['ndcg'], 'validation_recall': metrics['recall']})
    config, state, losses = best_model
    chosen = BPRMatrixFactorization(plan.train, plan.catalog, positives, **config)
    chosen.restore(state)
    chosen.epochs, chosen.losses, chosen.cancel_check = best_epoch, losses[:best_epoch], cancel_check
    selection = {'method': 'highest validation macro NDCG@K, then Recall@K; ties prefer fewer factors/epochs and lower regularization',
                 'selected': {**chosen.config, 'epochs': best_epoch}, 'trials': trials,
                 'search_configs': configs, 'epoch_checkpoints': list(checkpoints),
                 'test_used_for_selection': False}
    return chosen, selection


def execute_bpr(frame, dataset, top_k, seed, cancel_check=None, *, configs=None,
                checkpoints=DEFAULT_CHECKPOINTS, progress=None):
    """Return an unpersisted result; common job service writes immutable artifacts."""
    from app.evaluation import prepare_protocol, evaluate_rankings
    from app.recommendation import construct_result
    started = time.perf_counter()
    if cancel_check:
        cancel_check()
    plan = prepare_protocol(frame, dataset, top_k=top_k, seed=seed)
    if not plan.users['test']:
        raise ValueError('BPR requires eligible test users under the shared training-only protocol')
    model, selection = select_bpr(plan, seed, configs=configs, checkpoints=checkpoints,
                                  cancel_check=cancel_check, progress=progress)
    validation = evaluate_rankings(plan, model, split='valid', cancel_check=cancel_check)
    # Test is evaluated exactly once after validation has selected all settings.
    test = evaluate_rankings(plan, model, split='test', cancel_check=cancel_check)
    training = {'implementation': 'local NumPy BPR matrix factorization with item bias and mini-batch SGD',
                'reference': 'https://proceedings.mlr.press/r7/rendle09a.html',
                'selection': selection, 'training_positive_pairs': len(model.pairs),
                'negative_sampling': 'uniform rejection over full training-exposure catalog excluding every user training exposure',
                'negative_label_caveat': 'unobserved catalog draws are a learning assumption, not verified dislikes',
                'training_loss_by_epoch': model.losses,
                'history_policy': 'all weights and mappings fit training only; no validation/test feedback updates',
                'environment': {'python': platform.python_version(), 'numpy': np.__version__,
                                'platform': platform.platform()}}
    result = construct_result(plan, dataset, 'bpr', seed, started, validation, test,
                              training_config=training,
                              logs=['BPR-MF是成熟成对排序算法的本地NumPy实现；不是SASRec/LightGCN。',
                                    '全部参数及轮数只按验证集选择；测试仅在选择结束后评估一次。',
                                    '未观察目录项是采样训练假设，不是已证实的负反馈；来源仍待上游核验。'])
    archive = io.BytesIO()
    np.savez_compressed(archive, users=np.asarray(model.users), items=np.asarray(model.catalog),
                        **model.state(), epochs=np.asarray(model.epochs), losses=np.asarray(model.losses))
    result['_model_artifacts'] = {'model.npz': archive.getvalue()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-id', default='shortvideo', choices=['shortvideo','vk_lsvd'])
    parser.add_argument('--top-k', type=int, default=10, choices=[5,10,20])
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--output', type=Path, default=ROOT/'research/outputs/bpr-current.json')
    parser.add_argument('--persist', action='store_true', help='Register result and hashed artifacts in the local workbench')
    args = parser.parse_args()
    from app import storage, pipeline
    from app.recommendation import persist_result
    engine = storage.make_engine()
    try:
        dataset = storage.get_dataset(engine, args.dataset_id)
        versions = pipeline.list_versions(engine, args.dataset_id)
        current = next((version for version in versions if version['version'] == dataset['version']), None)
        if not current:
            raise ValueError('Current data version has no immutable snapshot provenance')
        dataset['snapshot_sha256'] = current['snapshot_sha256']
        frame = storage.read_behaviors(engine, args.dataset_id)
        result = execute_bpr(frame, dataset, args.top_k, args.seed,
                             progress=lambda update: print(json.dumps(update), flush=True))
        if args.persist:
            persist_result(engine, result)
        else:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            for name, content in result.get('_model_artifacts',{}).items():
                args.output.with_name(args.output.stem + '-' + name).write_bytes(content)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({key:value for key,value in result.items() if not key.startswith('_')},
                                         ensure_ascii=False, indent=2, allow_nan=False), encoding='utf8')
        print(json.dumps({'status':result['status'],'id':result['id'],'metrics':result['metrics'],
                          'output':str(args.output)},ensure_ascii=False),flush=True)
    finally:
        engine.dispose()


if __name__ == '__main__': main()
