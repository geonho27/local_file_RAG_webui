import argparse

from scripts.full_sync import run_full_sync


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Incremental indexing (new/modified files)")
    parser.add_argument("--dry-run", action="store_true", help="Show plan only")
    parser.add_argument("--state-path", type=str, default=None, help="Override state file path")
    parser.add_argument(
        "--failure-report-path",
        type=str,
        default=None,
        help="Override failure report output path (JSON)",
    )
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    return run_full_sync(
        dry_run=args.dry_run,
        state_path=args.state_path,
        failure_report_path=args.failure_report_path,
    )


if __name__ == "__main__":
    raise SystemExit(main())
