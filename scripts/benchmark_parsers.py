"""Measure extraction time and output coverage over local, non-sensitive samples."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from app.ingestion.parsers import router
from app.ingestion.preprocessors.normalize import extraction_quality


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("documents", type=Path, nargs="+")
    cli.add_argument("--runs", type=int, default=3)
    args = cli.parse_args()
    if args.runs < 2:
        cli.error("--runs must be at least 2 to measure both cold and warm parsing")

    results = []
    for strategy in ("docling", "native"):
        router.settings = router.settings.model_copy(update={
            "PARSER_PROVIDER": strategy, "PARSER_FALLBACK_ENABLED": False,
            **{setting: "default" for setting in router._OVERRIDE_NAMES.values()},
        })
        for path in args.documents:
            durations = []
            document_id = str(uuid4())
            for _ in range(args.runs):
                start = perf_counter()
                parsed = router.parse_file(path, document_id, path.name)
                durations.append((perf_counter() - start) * 1000)
            results.append({
                "filename": path.name, "strategy": strategy, "parser": parsed.parser,
                "first_ms": round(durations[0], 1), "repeat_median_ms": round(median(durations[1:]), 1),
                "page_count": parsed.page_count, **extraction_quality(parsed),
            })
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
