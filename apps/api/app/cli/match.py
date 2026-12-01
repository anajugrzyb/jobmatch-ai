"""Local CLI for deterministic matching evaluations."""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.modules.matching.contracts import (
    InsufficientCriteriaError,
    MatchingError,
    MatchNotFoundError,
)
from app.modules.matching.service import MatchingService


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def _nonnegative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return parsed


def _limit_int(value: str) -> int:
    parsed = _positive_int(value)
    if parsed > 100:
        raise argparse.ArgumentTypeError("must be between 1 and 100")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli.match")
    subparsers = parser.add_subparsers(dest="command", required=True)

    evaluate = subparsers.add_parser("evaluate")
    evaluate.add_argument("--profile-id", type=_positive_int, required=True)
    evaluate.add_argument("--job-id", type=_positive_int, required=True)

    get = subparsers.add_parser("get")
    get.add_argument("--evaluation-id", type=_positive_int, required=True)

    listing = subparsers.add_parser("list")
    listing.add_argument("--profile-id", type=_positive_int, required=True)
    listing.add_argument("--job-id", type=_positive_int)
    listing.add_argument("--limit", type=_limit_int, default=20)
    listing.add_argument("--offset", type=_nonnegative_int, default=0)

    reevaluate = subparsers.add_parser("re-evaluate")
    reevaluate.add_argument("--evaluation-id", type=_positive_int, required=True)

    for command in (evaluate, get, listing, reevaluate):
        command.add_argument("--format", choices=("human", "json"), default="human")
    return parser


def _render_human(payload: object) -> str:
    if isinstance(payload, list):
        return (
            "\n".join(
                f"Evaluation {item['id']}: score={item['score']} freshness={item['freshness']}"
                for item in payload
            )
            or "No evaluations found."
        )
    item = payload
    assert isinstance(item, dict)
    return (
        f"Evaluation {item['id']}\n"
        f"Score: {item['score']} (coverage {item['coverage']})\n"
        f"Freshness: {item['freshness']}\n"
        "Advisory result only; no job application was submitted."
    )


def _print_error(code: str, message: str, output_format: str) -> None:
    if output_format == "json":
        print(json.dumps({"error": {"code": code, "message": message}}), file=sys.stderr)
    else:
        print(f"Error [{code}]: {message}", file=sys.stderr)


def main(
    argv: Sequence[str] | None = None,
    *,
    session_factory: Callable[[], Session] = SessionLocal,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    output_format = args.format
    session = session_factory()
    try:
        service = MatchingService(session)
        if args.command == "evaluate":
            payload: Any = service.evaluate(args.profile_id, args.job_id)
            session.commit()
        elif args.command == "get":
            payload = service.get(args.evaluation_id)
        elif args.command == "list":
            payload = service.list(args.profile_id, args.job_id, args.limit, args.offset)
        else:
            payload = service.re_evaluate(args.evaluation_id)
            session.commit()
        if output_format == "json":
            print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        else:
            print(_render_human(payload))
        return 0
    except MatchNotFoundError as error:
        session.rollback()
        _print_error(error.code, str(error), output_format)
        return 3
    except InsufficientCriteriaError as error:
        session.rollback()
        _print_error(error.code, str(error), output_format)
        return 4
    except MatchingError as error:
        session.rollback()
        _print_error(error.code, "Matching operation failed.", output_format)
        return 5
    except Exception:  # noqa: BLE001 - outer CLI boundary must suppress tracebacks
        session.rollback()
        _print_error("internal_error", "Matching operation failed.", output_format)
        return 5
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
