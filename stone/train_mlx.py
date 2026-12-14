"""Run Stone's QLoRA/LoRA fine-tuning through mlx-lm.

The wrapper keeps the base model, data manifest, adapter path, and command
line configuration in one auditable place.  It never overwrites the base model.
"""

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
    training = config["training"]
    parser = argparse.ArgumentParser(description="训练 Stone 的 Qwen LoRA 适配器")
    parser.add_argument("--iters", type=int, default=training["iters"])
    parser.add_argument("--model", default=config["base_model"])
    parser.add_argument("--adapter-path", default=config["artifact_dir"])
    parser.add_argument("--resume-adapter-file", default="")
    parser.add_argument("--batch-size", type=int, default=training["batch_size"])
    parser.add_argument("--learning-rate", type=float, default=training["learning_rate"])
    parser.add_argument("--max-seq-length", type=int, default=training["max_seq_length"])
    parser.add_argument("--num-layers", type=int, default=training.get("lora_layers", 8))
    parser.add_argument("--save-every", type=int, default=training.get("save_every", 100))
    parser.add_argument("--steps-per-eval", type=int, default=training.get("steps_per_eval", 200))
    parser.add_argument("--steps-per-report", type=int, default=training.get("steps_per_report", 10))
    parser.add_argument("--seed", type=int, default=training["seed"])
    parser.add_argument("--fine-tune-type", default=training.get("fine_tune_type", "lora"), choices=("lora", "dora", "full"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    data_dir = ROOT / "data" / "processed"
    for filename in ("train.jsonl", "valid.jsonl"):
        if not (data_dir / filename).exists():
            raise SystemExit(f"缺少 {data_dir / filename}，请先运行 collect_sources.py 和 build_dataset.py")
    adapter_path = Path(args.adapter_path)
    if not adapter_path.is_absolute():
        adapter_path = ROOT.parent / adapter_path
    adapter_path.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "mlx_lm.lora",
        "--model",
        args.model,
        "--train",
        "--data",
        str(data_dir),
        "--iters",
        str(args.iters),
        "--batch-size",
        str(args.batch_size),
        "--learning-rate",
        str(args.learning_rate),
        "--max-seq-length",
        str(args.max_seq_length),
        "--adapter-path",
        str(adapter_path),
        "--fine-tune-type",
        args.fine_tune_type,
        "--num-layers",
        str(args.num_layers),
        "--seed",
        str(args.seed),
        "--save-every",
        str(args.save_every),
        "--steps-per-eval",
        str(args.steps_per_eval),
        "--steps-per-report",
        str(args.steps_per_report),
    ]
    if training.get("mask_prompt", False):
        command.append("--mask-prompt")
    if args.resume_adapter_file:
        command.extend(["--resume-adapter-file", args.resume_adapter_file])
    run_info = {
        "model_name": config["model_name"],
        "base_model": args.model,
        "adapter_path": str(adapter_path),
        "data_dir": str(data_dir),
        "iters": args.iters,
        "batch_size": args.batch_size,
        "learning_rate": args.learning_rate,
        "max_seq_length": args.max_seq_length,
        "num_layers": args.num_layers,
        "save_every": args.save_every,
        "steps_per_eval": args.steps_per_eval,
        "steps_per_report": args.steps_per_report,
        "seed": args.seed,
        "resume_adapter_file": args.resume_adapter_file or None,
        "dataset_manifest": str(data_dir / "manifest.json"),
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": command,
    }
    (adapter_path / "stone_run.json").write_text(json.dumps(run_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(run_info, ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    subprocess.run(command, check=True)
    run_info["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (adapter_path / "stone_run.json").write_text(json.dumps(run_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
