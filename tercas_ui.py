"""Presentation-only helpers. The v6 project and engineering engine stay canonical in kN/m."""
from __future__ import annotations

from copy import deepcopy
import json
import math
import re

from tercas.project import import_project_json, project_fingerprint

AREA_FIELDS = ("g_metal_kNm", "g_roof_kNm", "q_kNm", "wind_down_kNm", "wind_up_kNm")
UI_KEY = "interface_acoes"
DECIMAL_PATTERN = re.compile(r"[+-]?(?:[0-9]+(?:[,.][0-9]+)?|[,.][0-9]+)(?:[eE][+-]?[0-9]+)?\Z")


def format_decimal(value: float | None, digits: int = 2) -> str:
    return "" if value is None else f"{value:.{digits}f}".replace(".", ",")


def parse_decimal(value: str | None, *, minimum=None, maximum=None, optional=False) -> float | None:
    raw = (value or "").strip()
    if not raw and optional:
        return None
    if not DECIMAL_PATTERN.fullmatch(raw):
        raise ValueError("Informe um número com vírgula decimal (sem separador de milhar).")
    result = float(raw.replace(",", "."))
    if not math.isfinite(result):
        raise ValueError("Informe um número finito.")
    if minimum is not None and result < minimum:
        raise ValueError(f"Valor mínimo: {str(minimum).replace('.', ',')}.")
    if maximum is not None and result > maximum:
        raise ValueError(f"Valor máximo: {str(maximum).replace('.', ',')}.")
    return result


def default_load_ui() -> dict:
    # Values/effective are the last rendered intensities and widths, not engine fields.
    return dict(entry="linear", main=1.0, separate=False, live=None, wind=None,
                values={}, effective={}, last_mode=None, epoch=0)


def effective_widths(state: dict) -> dict:
    main = state['main'] if state['entry'] == 'area' else None
    live = (state['live'] or main) if main is not None and state['separate'] else main
    wind = (state['wind'] or main) if main is not None and state['separate'] else main
    return dict(zip(AREA_FIELDS, (main, main, live, wind, wind)))


def dimensions_for_export(state: dict) -> dict:
    return {key: state[key] for key in ('entry', 'main', 'separate', 'live', 'wind')}


def project_ui_json(project: dict, state: dict) -> str:
    """UI extension is external to strict v6; all engine fields remain numeric."""
    data = deepcopy(project)
    if dimensions_for_export(state) != dimensions_for_export(default_load_ui()):
        data[UI_KEY] = dimensions_for_export(state)
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)


def import_ui_json(content: str | bytes) -> tuple[dict, dict]:
    if len(content) > 1_000_000:
        raise ValueError("O arquivo de projeto deve ter até 1 MB.")
    if isinstance(content, bytes):
        try:
            content = content.decode('utf-8-sig')
        except UnicodeError as exc:
            raise ValueError('Arquivo inválido. Use JSON com codificação UTF-8.') from exc
    try:
        data = json.loads(content)
    except (ValueError, UnicodeError) as exc:
        raise ValueError('Arquivo inválido. Selecione um projeto JSON exportado pelo aplicativo.') from exc
    state = default_load_ui()
    if isinstance(data, dict) and UI_KEY in data:
        meta = data.pop(UI_KEY)
        if not isinstance(meta, dict) or set(meta) != set(dimensions_for_export(state)):
            raise ValueError('Dados de interface das ações inválidos.')
        if meta['entry'] not in ('linear', 'area') or type(meta['separate']) is not bool:
            raise ValueError('Unidade ou bases tributárias inválidas.')
        for key in ('main','live','wind'):
            val = meta[key]
            if key != 'main' and val is None:
                continue
            if isinstance(val, bool) or not isinstance(val,(int,float)) or not math.isfinite(val) or val < .001:
                raise ValueError('Faixas tributárias devem ser números finitos de no mínimo 0,001 m.')
        state.update(meta)
    # The strict existing validator receives only the unchanged project schema.
    project = import_project_json(json.dumps(data, ensure_ascii=False))
    return project, state


def project_for_profile(value: dict, entry: dict, *, reset_section_fields: bool = False) -> dict:
    """Reuse the same profile swap semantics in single and batch calculations."""
    value = deepcopy(value)
    changed = value['profile'] != entry['profile']
    value['profile'] = deepcopy(entry['profile'])
    value['material']['nu'] = 0.3
    value['member']['minor_critical_mode'] = 'automatic'
    for field in ('ml_minor_pos_kNm', 'ml_minor_neg_kNm', 'mdist_minor_pos_kNm',
                  'mdist_minor_neg_kNm', 'mdist_major_kNm', 'mdist_minor_kNm'):
        value['member'][field] = None
    value['member']['minor_critical_source'] = ''
    if changed or reset_section_fields:
        value['member']['ndist_kN'] = None
        value['tension'] = dict.fromkeys(('an0_mm2', 'an_mm2', 'ct'), None)
    return value


def batch_fingerprint(value: dict, entries: list[dict]) -> tuple:
    # Ignore the displayed profile and its profile-specific data; retain every shared input and filter.
    return (project_fingerprint(project_for_profile(value, entries[0], reset_section_fields=True)),
            tuple(entry['id'] for entry in entries)) if entries else ('', ())


def summarize_result(entry: dict, result: dict) -> dict:
    checks = result.get('checks', [])
    governing = result.get('governing') or {}
    return {'id': entry['id'], 'label': entry['label'], 'status': result['overall_status'],
            'mass': result['section']['mass'], 'utilization': governing.get('utilization'),
            'governing': governing.get('label', ''), 'case': governing.get('case_id') or '',
            'fail': sum(c.get('status') == 'fail' for c in checks),
            'pending': sum(c.get('status') == 'pending' for c in checks),
            'excluded': sum(c.get('status') == 'excluded' for c in checks), 'error': ''}
