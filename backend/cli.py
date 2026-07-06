from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cad_runner import create_run
from freeform import create_freeform_generation_run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="codex-cad")
    subparsers = parser.add_subparsers(dest="command", required=True)
    generate = subparsers.add_parser("generate", help="Generate a CAD run.")
    generate.add_argument("--mode", choices=["template", "freeform"], default="template")
    generate.add_argument("--prompt", required=True)
    generate.add_argument("--image", action="append", default=[])
    generate.add_argument("--dimension-notes", default="")
    generate.add_argument("--visual-check", action="store_true")
    generate.add_argument("--timeout-seconds", type=int, default=60)
    generate.add_argument("--part-type-hint", default=None)
    generate.add_argument("--spec-builder-mode", default="rule_based")

    args = parser.parse_args(argv)
    if args.command == "generate":
        if args.mode == "freeform":
            for image in args.image:
                if not Path(image).is_file():
                    raise SystemExit(f"image not found: {image}")
            result = create_freeform_generation_run(
                args.prompt,
                image_paths=args.image,
                dimension_notes=args.dimension_notes,
                visual_check=args.visual_check,
                timeout_seconds=args.timeout_seconds,
            )
        else:
            result = create_run(
                args.prompt,
                part_type_hint=args.part_type_hint,
                timeout_seconds=args.timeout_seconds,
                spec_builder_mode=args.spec_builder_mode,
            )
        print(
            json.dumps(
                {
                    "run_id": result["run_id"],
                    "status": result["validation_report"]["status"],
                    "run_dir": str(result["run_dir"]),
                    "validation_report": result["validation_report"],
                },
                indent=2,
            )
        )
        return 0 if result["validation_report"]["status"] == "success" else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
