"""Evaluate a Stone adapter with mlx-lm and save the run metadata."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"


def main() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description="评估 Stone LoRA 适配器的验证集损失")
    parser.add_argument("--model", default=config["base_model"])
    parser.add_argument("--adapter-path", default=config["artifact_dir"])
    parser.add_argument("--data", default=str(ROOT / "data" / "processed"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    adapter_path = Path(args.adapter_path)
    if not adapter_path.is_absolute():
        adapter_path = ROOT.parent / adapter_path
    command = [
        sys.executable,
        "-m",
        "mlx_lm.lora",
        "--model",
        args.model,
        "--adapter-path",
        str(adapter_path),
        "--data",
        args.data,
        "--test",
    ]
    record = {
        "model_name": config["model_name"],
        "base_model": args.model,
        "adapter_path": str(adapter_path),
        "data_dir": args.data,
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": command,
    }
    print(json.dumps(record, ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
