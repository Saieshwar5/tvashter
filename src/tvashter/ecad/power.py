"""Battery runtime, USB-C charge duration, and PCB thermal power dissipation estimator."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..yaml_io import load_yaml_file
from .blockmap import ensure_block_diagram

BATTERY_CAPACITY_MAH: dict[str, dict[str, float]] = {
    "lipo_603450": {"capacity_mah": 1000.0, "nominal_v": 3.7},
    "lipo_803040": {"capacity_mah": 950.0, "nominal_v": 3.7},
    "cell_18350": {"capacity_mah": 1100.0, "nominal_v": 3.7},
    "cell_18650": {"capacity_mah": 3200.0, "nominal_v": 3.7},
    "cell_21700": {"capacity_mah": 5000.0, "nominal_v": 3.7},
}


def analyze_power_budget(project_root: Path, active_duty_cycle: float = 0.25) -> dict[str, Any]:
    """Compute realistic active/sleep current, battery runtime, charge time, and heat in Watts."""
    duty = max(0.01, min(1.0, float(active_duty_cycle)))
    doc = ensure_block_diagram(project_root)
    ecad = doc.get("ecad", {})
    blocks = ecad.get("blocks", [])

    params_path = project_root / "specs" / "params.yaml"
    params = load_yaml_file(params_path).get("parameters", {}) if params_path.exists() else {}
    bat_key = "lipo_603450"
    if isinstance(params.get("battery_type"), dict):
        bat_key = str(params["battery_type"].get("value", bat_key))
    bat = BATTERY_CAPACITY_MAH.get(bat_key, {"capacity_mah": 1000.0, "nominal_v": 3.7})

    active_ma = sum(float(b.get("active_ma", 0.0)) for b in blocks)
    sleep_ma = sum(float(b.get("sleep_ma", 0.0)) for b in blocks)
    avg_ma = active_ma * duty + sleep_ma * (1.0 - duty)

    usable_mah = bat["capacity_mah"] * 0.85  # 85% usable capacity for battery longevity
    runtime_hours = round(usable_mah / max(0.1, avg_ma), 1)
    runtime_days = round(runtime_hours / 24.0, 2)

    charge_ma = next(
        (float(b.get("charge_current_ma", 500.0)) for b in blocks if b.get("role") == "charger"),
        500.0,
    )
    charge_hours = round((bat["capacity_mah"] / max(50.0, charge_ma)) * 1.25, 2)  # CC + CV tail

    # Active thermal power: load at 3.3V + LDO dropout heat (3.7V - 3.3V) + worst-case charger heat
    load_power_w = (active_ma / 1000.0) * 3.3
    ldo_loss_w = (active_ma / 1000.0) * max(0.0, bat["nominal_v"] - 3.3)
    charger_loss_w = (charge_ma / 1000.0) * (5.0 - bat["nominal_v"]) * 0.45  # average during CC charge
    steady_heat_w = round(load_power_w + ldo_loss_w, 3)
    charging_peak_heat_w = round(steady_heat_w + charger_loss_w, 3)

    return {
        "battery_type": bat_key,
        "battery_capacity_mah": bat["capacity_mah"],
        "active_duty_cycle": duty,
        "active_current_ma": round(active_ma, 2),
        "sleep_current_ma": round(sleep_ma, 2),
        "average_current_ma": round(avg_ma, 2),
        "estimated_runtime_hours": runtime_hours,
        "estimated_runtime_days": runtime_days,
        "charge_current_ma": charge_ma,
        "estimated_charge_hours": charge_hours,
        "steady_heat_watts": steady_heat_w,
        "charging_peak_heat_watts": charging_peak_heat_w,
    }
