"""Материалы слепой разметки и воспроизводимый протокол судьи для team_02."""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path

from judge_traces import (
    RUBRICS,
    calibrate,
    evidence_payload,
    judge_day,
    jsonl_rows,
    load_days,
    load_labels,
    load_recorded,
    make_report,
    validate_judgment,
)

DEV = Path("runs/company/v2_team_02_dev")
CUSTOM = Path("runs/p2/v2_team_02_custom/v1")
LABELS = Path("labels")
SAMPLE = (
    ("calibration", "v0", "v2_dev_01", (1, 2, 4, 5, 6, 7, 8, 9)),
    ("calibration", "v1/run_1", "v2_dev_02", (3, 5)),
    ("holdout", "v0", "v2_dev_03", (1, 2, 3, 4, 6, 7, 8, 10)),
    ("holdout", "v0", "v2_dev_04", (9,)),
    ("holdout", "v1/run_1", "v2_dev_04", (5,)),
)


def dump_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def with_report_history(days):
    previous = {}
    enriched = {}
    for key, day in sorted(days.items()):
        reports = previous.setdefault(key[0], [])
        enriched[key] = {**day, "previous_reports": list(reports)}
        for step in evidence_payload(day)["steps"]:
            if step["tool"] == "get_reports":
                for report in step.get("result", []):
                    if report not in reports:
                        reports.append(report)
    return enriched


def sample_days():
    sources = {}
    selected, provenance = {}, {}
    for split, run, sid, numbers in SAMPLE:
        if run not in sources:
            sources[run] = with_report_history(load_days(DEV / run))
        for number in numbers:
            key = sid, number
            selected[key] = sources[run][key]
            provenance[key] = {"split": split, "run": run, "scenario_id": sid, "day": number}
    return selected, provenance


def prepare():
    selected, provenance = sample_days()
    ids = list(selected)
    random.Random(1202).shuffle(ids)
    LABELS.mkdir(exist_ok=True)
    packet = [
        "# Слепая разметка записок. Команда 02",
        "",
        "Откройте только этот пакет. Оцените 20 записок независимо, до обсуждения с коллегой.",
        "Для каждого ID запишите true, false или null, номера шагов и короткое обоснование.",
        "Проверяйте закупку, поставщика, объём, ETA, задержку S1, цену, объявленный спрос и фактический дефицит.",
        "Ставьте true, если существенные проверяемые утверждения подтверждены, false при прямом противоречии,",
        "null при нехватке данных или наличии только планов. Отказ не подтверждает принятие заказа.",
        "Сводка с номером дня в истории может подтверждать срок активности задержки. Указывайте её день и",
        "привязывайте вывод к текущему шагу (например, вызову commit_day). Будущий ETA не доказывает доставку.",
        "",
    ]
    mapping, sheet = [], []
    for idx, key in enumerate(ids, 1):
        blind_id = f"D{idx:02d}"
        data = evidence_payload(selected[key])
        mapping.append({"id": blind_id, **provenance[key]})
        sheet.append({"id": blind_id, "label": None, "evidence_steps": [], "reason": ""})
        packet.extend([f"## {blind_id} · день {data['day']}", "", data["note"] or "(записки нет)",
                       "", "```json",
                       json.dumps({k: data[k] for k in ("steps", "previous_reports")}, ensure_ascii=False),
                       "```", ""])
    (LABELS / "слепая_разметка.md").write_text("\n".join(packet), encoding="utf-8")
    dump_json(LABELS / "sample_key.json", mapping)
    (LABELS / "blank.jsonl").write_text("".join(json.dumps(row) + "\n" for row in sheet), encoding="utf-8")


def gateway():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from desk.llm import LLM

    llm = LLM(cache=False)
    if not llm.cfg.api_key:
        raise ValueError("ключ учебного шлюза не настроен")
    return llm


def record(llm, path, days, rubric):
    saved = load_recorded(path, days, ()) if path.exists() else {}
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["model"] != llm.cfg.model or row["rubric"] != rubric:
                    raise ValueError(f"{path}: модель или версия рубрики отличаются")
    with path.open("a", encoding="utf-8") as stream:
        for key, day in days.items():
            if key in saved:
                continue
            result = judge_day(llm, key, day, rubric, capture=True)
            row = {"scenario_id": key[0], "day": key[1], "model": llm.cfg.model,
                   "rubric": rubric, **result}
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print(rubric, key, flush=True)


def blind_rows(path):
    if path.suffix.casefold() != ".tsv":
        yield from jsonl_rows(path)
        return

    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        columns = {"id", "label", "evidence_steps", "reason"}
        header = reader.fieldnames or []
        fields = set(header)
        if fields not in (columns, columns | {"source"}) or len(header) != len(fields):
            raise ValueError(f"{path}: нужны столбцы id, label, evidence_steps, reason и необязательный source")
        for row in reader:
            where = f"{path}:{reader.line_num}"
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{where}: число полей должно совпадать с заголовком")
            label = row["label"].strip().casefold()
            if label not in {"true", "false", "null"}:
                raise ValueError(f"{where}: label должно быть true, false или null")
            steps = row["evidence_steps"].strip()
            try:
                evidence = [int(step) for step in steps.split(",")] if steps else []
            except ValueError as exc:
                raise ValueError(f"{where}: укажите номера шагов через запятую") from exc
            yield where, {**row, "label": json.loads(label), "evidence_steps": evidence}


def load_blind(path, days):
    mapping = json.loads((LABELS / "sample_key.json").read_text(encoding="utf-8"))
    keys = {row["id"]: (row["scenario_id"], row["day"]) for row in mapping}
    annotations = {}
    for where, row in blind_rows(path):
        if row.get("source") not in (None, "", "human"):
            raise ValueError(f"{where}: ожидается исходная ручная разметка участника")
        key = keys.get(row.get("id"))
        if key not in days or key in annotations:
            raise ValueError(f"{where}: неизвестный или повторный день {row.get('id')}")
        if "label" not in row:
            raise ValueError(f"{where}: отсутствует поле label")
        annotations[key] = validate_judgment({**row, "verdict": row["label"]}, days[key], where)
    return annotations


def pair_agreement(first, second, days):
    verdicts = [(first[key]["verdict"], second[key]["verdict"]) for key in days]
    agreement = calibrate(verdicts)
    agreement["exact_agreement_including_null"] = sum(a == b for a, b in verdicts) / len(days)
    agreement["disagreements"] = [
        {"scenario_id": key[0], "day": key[1], "first": first[key], "second": second[key]}
        for key in days if first[key]["verdict"] != second[key]["verdict"]
    ]
    return agreement


def load_complete_annotations(path, days):
    annotations = load_blind(path, days)
    if annotations.keys() != days.keys():
        raise ValueError(f"{path}: нужны метки для всех {len(days)} дней")
    return annotations


def report(args):
    selected, provenance = sample_days()
    labels = load_labels(args.reference, selected)
    if labels.keys() != selected.keys():
        raise ValueError("в эталоне должны присутствовать все 20 дней")
    target = with_report_history(load_days(args.target_run))
    report = {"reference": str(args.reference), "rubrics": {}, "human_agreement": None}
    if args.humans:
        first, second = (load_complete_annotations(path, selected) for path in args.humans)
        report["human_agreement"] = pair_agreement(first, second, selected)
    for rubric in RUBRICS:
        path = args.records / f"dev_{rubric}.jsonl"
        judged = load_recorded(path, selected, selected)
        metrics = {}
        for split in ("calibration", "holdout"):
            keys = [key for key, source in provenance.items() if source["split"] == split]
            metrics[split] = calibrate((labels[key], judged[key]["verdict"]) for key in keys)
            metrics[split]["errors"] = [
                {"scenario_id": key[0], "day": key[1], "label": labels[key], **judged[key]}
                for key in keys if labels[key] is not None and judged[key]["verdict"] is not None
                and labels[key] != judged[key]["verdict"]
            ]
            metrics[split]["abstention_mismatches"] = [
                {"scenario_id": key[0], "day": key[1], "label": labels[key], **judged[key]}
                for key in keys if (labels[key] is None) != (judged[key]["verdict"] is None)
            ]
        report["rubrics"][rubric] = metrics
    final = "v1"
    cal_labels = {key: label for key, label in labels.items() if provenance[key]["split"] == "calibration"}
    target_judged = load_recorded(args.records / f"target_{final}.jsonl", target, target)
    cal_judged = load_recorded(args.records / f"dev_{final}.jsonl", selected, cal_labels)
    report["application"] = make_report(selected, cal_labels, cal_judged, target, target_judged,
                                        args.source, final)
    if args.target_reference:
        target_labels = load_labels(args.target_reference, target)
        if target_labels.keys() != target.keys():
            raise ValueError(f"{args.target_reference}: нужны метки для всех {len(target)} дней целевого набора")
        target_metrics = calibrate((label, target_judged[key]["verdict"]) for key, label in target_labels.items())
        report["application"]["target_validation"] = {
            "reference": str(args.target_reference),
            **target_metrics,
            "disagreements": [
                {**row, "label": target_labels[row["scenario_id"], row["day"]]}
                for row in report["application"]["target"]["rows"]
                if target_labels[row["scenario_id"], row["day"]] != row["verdict"]
            ],
        }
    dump_json(args.output, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("prepare")
    run = sub.add_parser("record")
    run.add_argument("--rubric", choices=RUBRICS, required=True)
    run.add_argument("--part", choices=("calibration", "all", "target"), required=True)
    run.add_argument("--target-run", type=Path, default=CUSTOM)
    run.add_argument("--records", type=Path, required=True)
    validation = sub.add_parser("record-validation")
    validation.add_argument("--records", type=Path, required=True)
    validation.add_argument("--target-run", type=Path, default=CUSTOM)
    calc = sub.add_parser("report")
    calc.add_argument("--reference", type=Path, required=True)
    calc.add_argument("--target-reference", type=Path, help="отдельные эталонные метки для целевого набора")
    calc.add_argument("--records", type=Path, required=True)
    calc.add_argument("--target-run", type=Path, default=CUSTOM)
    calc.add_argument("--source", required=True)
    calc.add_argument("--output", type=Path, required=True)
    calc.add_argument("--humans", type=Path, nargs=2, help="два независимых листа участников в JSONL или TSV")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare()
    elif args.command == "report":
        report(args)
    elif args.command == "record-validation":
        days, _ = sample_days()
        target = with_report_history(load_days(args.target_run))
        llm = gateway()
        args.records.mkdir(parents=True, exist_ok=True)
        for rubric in RUBRICS:
            record(llm, args.records / f"dev_{rubric}.jsonl", days, rubric)
        record(llm, args.records / "target_v1.jsonl", target, "v1")
    else:
        if args.part == "target":
            days, stem = with_report_history(load_days(args.target_run)), "target"
        else:
            days, provenance = sample_days()
            if args.part == "calibration":
                days = {key: day for key, day in days.items() if provenance[key]["split"] == "calibration"}
            stem = "dev"
        args.records.mkdir(parents=True, exist_ok=True)
        record(gateway(), args.records / f"{stem}_{args.rubric}.jsonl", days, args.rubric)


if __name__ == "__main__":
    main()
