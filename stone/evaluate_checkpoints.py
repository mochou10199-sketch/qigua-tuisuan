"""Evaluate Stone checkpoints on fixed valid and test splits.

The mlx-lm CLI exposes test loss directly.  This wrapper presents the valid
split as a temporary test split as well, so checkpoint selection uses an
independent validation measurement instead of training loss.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


LOSS_RE = re.compile(r"Test loss\s+([0-9]+(?:\.[0-9]+)?),\s+Test ppl\s+([0-9]+(?:\.[0-9]+)?)")


def _run(model: str, adapter_path: Path, data_path: Path) -> dict[str, float | str]:
    env = {**os.environ, "HF_HUB_DISABLE_XET": "1"}
    command = [
        os.fspath(Path(__file__).resolve().parent.parent / ".stone-venv" / "bin" / "python"),
        "-m",
        "mlx_lm.lora",
        "--model",
        model,
        "--adapter-path",
        str(adapter_path),
        "--data",
        str(data_path),
        "--test",
        "--test-batches",
        "-1",
    ]
    result = subprocess.run(command, capture_output=True, text=True, env=env, check=False)
    output = result.stdout + "\n" + result.stderr
    match = LOSS_RE.search(output)
    if result.returncode or not match:
        raise RuntimeError(f"evaluation failed for {adapter_path}: {output[-2000:]}")
    return {"loss": float(match.group(1)), "ppl": float(match.group(2))}


def _data_for_split(source: Path, split: str, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("train.jsonl", "valid.jsonl", "test.jsonl"):
        target = destination / name
        if name == "test.jsonl":
            shutil.copy2(source / f"{split}.jsonl", target)
        else:
            shutil.copy2(source / name, target)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Stone LoRA checkpoints")
    parser.add_argument("--model", required=True)
    parser.add_argument("--artifact-dir", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--checkpoints", nargs="+", required=True)
    parser.add_argument("--baseline", default="")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    artifact_dir = Path(args.artifact_dir).resolve()
    data_dir = Path(args.data_dir).resolve()
    checkpoints = list(args.checkpoints)
    if args.baseline:
        checkpoints.insert(0, args.baseline)
    results: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory(prefix="stone-eval-") as temp:
        temp_root = Path(temp)
        split_dirs = {}
        for split in ("valid", "test"):
            split_dirs[split] = temp_root / split
            _data_for_split(data_dir, split, split_dirs[split])
        for checkpoint in checkpoints:
            if checkpoint == "active":
                checkpoint_file = artifact_dir / "adapters.safetensors"
                label = "active"
            else:
                checkpoint_file = artifact_dir / checkpoint
                label = checkpoint
            if not checkpoint_file.exists():
                raise SystemExit(f"missing checkpoint: {checkpoint_file}")
            eval_adapter = temp_root / label.replace("/", "_")
            eval_adapter.mkdir()
            shutil.copy2(artifact_dir / "adapter_config.json", eval_adapter / "adapter_config.json")
            (eval_adapter / "adapters.safetensors").symlink_to(checkpoint_file)
            row: dict[str, object] = {"checkpoint": label}
            row["valid"] = _run(args.model, eval_adapter, split_dirs["valid"])
            row["test"] = _run(args.model, eval_adapter, split_dirs["test"])
            results.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    payload = {
        "model": args.model,
        "artifact_dir": str(artifact_dir),
        "data_dir": str(data_dir),
        "results": results,
    }
    if args.output:
        Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
