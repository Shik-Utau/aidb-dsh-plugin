"""Paired-source temperature delivery; extracted unchanged from fixed scientific source."""
from math import isfinite
import re
MD_TYPE="molecular_dynamics"

def _number(value, *, minimum=0, positive=False):
    return type(value) in (int, float) and isfinite(value) and (value > minimum if positive else value >= minimum)


def temperature_series(record):
    """Return only a complete series from the MD frame's paired-source evidence."""
    facts = (record.get("source_metadata") or {}).get("vasp_facts") or {}
    sampling = facts.get("sampling") or {}
    values = sampling.get("temperature_series_kelvin")
    hashes = (facts.get("source") or {}).get("sha256") or {}
    dt = sampling.get("step_fs")
    steps = sampling.get("planned_ionic_steps")
    if (record.get("calculation_type") != MD_TYPE or sampling.get("stored_scope") != "final_frame"
            or not re.fullmatch(r"[a-f0-9]{64}", hashes.get("OUTCAR") or "")
            or type(steps) is not int or steps <= 0 or sampling.get("source_ionic_steps") != steps
            or record.get("frame_index") != steps - 1 or not _number(dt, positive=True)
            or not isinstance(values, list) or len(values) != steps
            or any(not _number(value) for value in values)
            or sampling.get("observed_temperature_kelvin") != values[-1]):
        raise ValueError("缺少与此末帧对应的完整 OUTCAR 温度记录")
    return dt, values, hashes["OUTCAR"]


def temperature_curve_html(record):
    dt, values, digest = temperature_series(record)
    low, high = min(values), max(values)
    margin = max((high - low) * 0.12, 1)
    low, high = max(0, low - margin), high + margin
    points = [(80 + 560 * index / max(len(values) - 1, 1), 250 - 210 * (value - low) / (high - low))
              for index, value in enumerate(values)]
    line = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
    markers = "".join(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="#146c83"/>' for x, y in points)
    ticks = "".join(f'<text x="74" y="{y}" text-anchor="end">{value:.1f}</text>'
                    for y, value in ((45, high), (150, (high + low) / 2), (255, low)))
    last_tick = f'<text x="640" y="272" text-anchor="middle">{dt * len(values):g}</text>' if len(values) > 1 else ""
    table = "".join(f"<tr><td>{step}</td><td>{step * dt:g}</td><td>{value}</td></tr>"
                    for step, value in enumerate(values, 1))
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>VASP AIMD 温度曲线</title>'
        '<style>body{margin:2em auto;padding:0 1em;max-width:48em;font:16px system-ui}'
        'svg{display:block;width:100%}td,th{padding:.3em 1em;text-align:right}p{overflow-wrap:anywhere}</style>'
        f'<h1>VASP AIMD 温度曲线</h1><p>OUTCAR SHA-256 {digest}</p>'
        '<svg viewBox="0 0 680 310" role="img" aria-label="温度（K）随模拟时间（fs）变化">'
        '<path d="M80 40V250H640" fill="none" stroke="#666"/>'
        '<path d="M80 40H640M80 145H640" stroke="#ddd"/>'
        f'<text x="80" y="22">温度（K）</text>{ticks}<text x="80" y="272" text-anchor="middle">{dt:g}</text>'
        f'{last_tick}<text x="360" y="300" text-anchor="middle">模拟时间（fs）</text>'
        f'<polyline points="{line}" fill="none" stroke="#146c83" stroke-width="2"/>{markers}</svg>'
        '<table><thead><tr><th>积分步</th><th>时间（fs）</th><th>温度（K）</th></tr></thead>'
        f'<tbody>{table}</tbody></table></html>'
    )
