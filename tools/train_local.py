"""Fit one choice probability from local public replays, without activating it."""
import argparse
import json
from pathlib import Path

from pukey.opponent import fit


def collect(folder):
    paths = sorted(p for p in folder.glob("*.jsonl") if p.is_file() and not p.is_symlink())
    if not paths:
        raise ValueError("每组至少需要一个已结算的 JSONL 回放")
    for path in paths:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        if not rows or rows[-1].get("stop") != "settlement":
            raise ValueError("请排除未结算回放、时序和操作日志")
        for row in rows:
            if row.get("incomplete") or "gaps" in row:
                raise ValueError("含人工空窗的回放不能用于训练或验证")
            before = row.get("before", {})
            if before.get("mode") != "fair" or "cheat" in row or "cheat" in before:
                raise ValueError("仅接受公开模式回放")
    return paths


def summarize(train, validation):
    result = fit(collect(train), validation=collect(validation))
    test = result["validation"]
    if not result["samples"] or not test["samples"]:
        raise ValueError("训练集或验证集没有可辨认的自由二选一，请增加已结算回放")
    return {
        "train_samples": result["samples"], "train_low": result["low_count"],
        "low_probability": result["low_probability"],
        "validation_samples": test["samples"], "validation_low": test["low_count"],
        "log_loss": test["log_loss"], "random_log_loss": test["random_log_loss"],
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--train", type=Path, required=True)
    cli.add_argument("--validation", type=Path, required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(summarize(args.train, args.validation), indent=2))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        cli.error(str(exc) if type(exc) is ValueError else "请核实目录权限和回放格式")
