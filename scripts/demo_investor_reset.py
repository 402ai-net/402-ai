#!/usr/bin/env python3
from __future__ import annotations

import os
import shutil
from pathlib import Path

OUTPUT_DIR = Path(os.getenv("DEMO_OUTPUT_DIR", Path(__file__).resolve().parents[1] / "demo_output"))


def main() -> None:
    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"cleared local demo output at {OUTPUT_DIR}")
    print("remote marketplace state is append-only; reruns use fresh timestamped task titles.")


if __name__ == "__main__":
    main()
