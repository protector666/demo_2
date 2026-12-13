import argparse
import json

from . import ingestion, kuairand_ingestion, pipeline, storage, vk_ingestion


def main():
    parser = argparse.ArgumentParser(description="PulseLens 真实数据导入")
    commands = parser.add_subparsers(dest="command", required=True)
    local = commands.add_parser("import-local")
    local.add_argument("--limit", type=int, default=100000)
    local.add_argument("--if-empty", action="store_true")
    recovered = commands.add_parser("import-recovered")
    recovered.add_argument("--cohort-users", type=int, default=1000)
    recovered.add_argument("--seed", type=int, default=42)
    recovered.add_argument("--max-events", type=int, default=200000)
    recovered.add_argument("--chunk-size", type=int, default=10000)
    recovered.add_argument("--snapshot-only", action="store_true")
    vk = commands.add_parser("import-vk")
    vk.add_argument("--source-root")
    vk.add_argument("--cohort-users", type=int, default=1000)
    vk.add_argument("--seed", type=int, default=42)
    vk.add_argument("--max-events", type=int, default=200000)
    vk.add_argument("--snapshot-only", action="store_true")
    kuairand = commands.add_parser("import-kuairand")
    kuairand.add_argument("--source-root", required=True)
    kuairand.add_argument("--cohort-users", type=int, default=1000)
    kuairand.add_argument("--seed", type=int, default=42)
    kuairand.add_argument("--max-events", type=int, default=200000)
    kuairand.add_argument("--snapshot-only", action="store_true")
    listing = commands.add_parser("versions")
    listing.add_argument("--dataset-id", choices=storage.DATASET_IDS, default="shortvideo")
    restore = commands.add_parser("restore-version")
    restore.add_argument("version")
    restore.add_argument("--dataset-id", choices=storage.DATASET_IDS, default="shortvideo")
    args = parser.parse_args()
    if args.command == "import-local" and not 100 <= args.limit <= 1000000:
        parser.error("--limit 必须在 100 到 1000000 之间。")
    engine = storage.make_engine()
    try:
        if args.command == "versions":
            pipeline.preserve_current(engine, args.dataset_id)
            result = pipeline.list_versions(engine, args.dataset_id)
        elif args.command == "restore-version":
            result = pipeline.restore_version(engine, args.dataset_id, args.version)
        elif args.command == "import-recovered":
            result = pipeline.import_recovered(engine, cohort_users=args.cohort_users, seed=args.seed,
                max_events=args.max_events, chunk_size=args.chunk_size, snapshot_only=args.snapshot_only)
        elif args.command == "import-vk":
            result = vk_ingestion.import_vk(engine, source_root=args.source_root, cohort_users=args.cohort_users,
                seed=args.seed, max_events=args.max_events, snapshot_only=args.snapshot_only)
        elif args.command == "import-kuairand":
            result = kuairand_ingestion.import_kuairand(engine, args.source_root, cohort_users=args.cohort_users,
                seed=args.seed, max_events=args.max_events, snapshot_only=args.snapshot_only)
        else:
            current = storage.get_dataset(engine, "shortvideo")
            if args.if_empty and current["rows"]:
                result = {"status": "skipped", "message": "保留已有数据版本", "rows": current["rows"]}
            elif args.if_empty and not ingestion.LOCAL_SOURCE.is_file():
                result = {"status": "skipped", "message": "未发现本地数据，请在数据管理中上传 CSV。", "rows": 0}
            else:
                result = ingestion.import_local(engine, args.limit)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(2, f"操作未完成：{exc}\n")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
