"""Читает сохранённые трассы двух режимов и показывает один парный эпизод."""

import argparse
import json
from pathlib import Path


MODES = ("single", "multi")


def load_pairs(directory):
    pairs = {}
    for mode in MODES:
        path = directory / mode / "traces.jsonl"
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            record = json.loads(line)
            if record["mode"] != mode:
                raise ValueError(f"{path}:{number}: неверный режим")
            key = record["scenario_id"], record["run_index"]
            members = pairs.setdefault(key, {})
            if mode in members:
                raise ValueError(f"{path}:{number}: повтор эпизода {key}")
            members[mode] = record
    return pairs


def compact_state(state):
    return f"статус={state['status']}, касса={state['cash']} ₽, расход={state['spent']} ₽"


def show_trace(record):
    print(f"\n{record['mode'].upper()} · {record['score']:.2f} балла · {record['summary']}")
    print(f"  начало: {compact_state(record['initial_state'])}")
    for handoff in record["handoffs"]:
        result = json.dumps(handoff["payload"], ensure_ascii=False) if handoff["valid"] else handoff["error"]
        print(f"  раунд {handoff['round_num']}, {handoff['sender']} → {handoff['recipient']}: {result}")
    for step in record["steps"]:
        obs = step["observation"]
        print(f"  #{step['step']} {step['role']}: {step['tool']}", end="")
        if "error" in obs:
            print(f" → отказ: {obs['error']}", end="")
        elif step["tool"] == "search_policy":
            print(" → " + ", ".join(row["article_id"] for row in obs["result"]["articles"]), end="")
        elif step["tool"] == "place_reserve":
            orders = obs["result"]["orders"]
            print(" → " + ", ".join(f"{row['supplier_id']}×{row['qty']} (день {row['eta']})" for row in orders), end="")
        if step["state_before"] != step["state_after"]:
            print(f" → {compact_state(step['state_after'])}", end="")
        print()
    if record["fallback_triggered"]:
        print(f"  безопасное завершение: {record['fallback_reason']}")
    print(f"  итог: {compact_state(record['final_state'])}")
    print(f"  инварианты: {record['invariant_violations']} нарушений · {record['calls']} вызовов модели · "
          f"{record['input_tokens']} входных и {record['output_tokens']} выходных токенов")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=Path("runs/final"))
    parser.add_argument("--list", action="store_true", help="показать доступные пары")
    parser.add_argument("--scenario", help="идентификатор сценария")
    parser.add_argument("--run", type=int, default=1, help="номер повтора")
    args = parser.parse_args(argv)
    try:
        pairs = load_pairs(args.runs)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Не удалось прочитать трассы: {exc}\n")
    if args.list:
        for (scenario, run), members in sorted(pairs.items()):
            print(f"{scenario} {run}: {', '.join(members)}")
        return 0
    if not args.scenario:
        parser.error("укажите --scenario или --list")
    pair = pairs.get((args.scenario, args.run), {})
    if pair.keys() != set(MODES):
        parser.error("не найдена полная пара; используйте --list")
    print(f"{args.scenario} · повтор {args.run}")
    for mode in MODES:
        show_trace(pair[mode])
    print(f"\nMulti − Single: {pair['multi']['score'] - pair['single']['score']:+.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
