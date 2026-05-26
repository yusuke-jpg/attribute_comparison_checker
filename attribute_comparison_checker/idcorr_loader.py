from __future__ import annotations

import csv
from pathlib import Path

from attribute_comparison_checker.models import IdCorrConfig, IdCorrMaps


def load_idcorr(config: IdCorrConfig) -> IdCorrMaps:
    by_type: dict[str, dict[str, str]] = {}
    reverse_by_type: dict[str, dict[str, str]] = {}
    rows: list[tuple[str, str, str]] = []
    with config.file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        if config.header:
            next(reader, None)
        for raw in reader:
            if len(raw) < 3:
                continue
            id_type, source_id, target_id = [item.strip() for item in raw[:3]]
            rows.append((id_type, source_id, target_id))
            by_type.setdefault(id_type, {})[source_id] = target_id
            reverse_by_type.setdefault(id_type, {})[target_id] = source_id
    return IdCorrMaps(raw_rows=rows, by_type=by_type, reverse_by_type=reverse_by_type)
