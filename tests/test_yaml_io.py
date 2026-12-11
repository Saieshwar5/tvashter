"""Tests for built-in YAML parsing and round-trip serialization."""

from pathlib import Path

from tvashter.yaml_io import dump_yaml_file, dumps_yaml, load_yaml_file, loads_yaml


def test_yaml_roundtrip_nested_structures(tmp_path: Path) -> None:
    sample = {
        "version": "0.1",
        "project": {"name": "Smart Air Monitor", "units": "mm"},
        "agents": ["claude", "codex", "antigravity"],
        "parameters": {
            "case_height_mm": {
                "value": 24.0,
                "min": 14.0,
                "max": 36.0,
                "locked_by_human": True,
            },
            "battery_type": {
                "value": "lipo_603450",
                "options": ["lipo_603450", "cell_18650"],
                "locked_by_human": False,
            },
        },
        "nested_list": [
            {"id": "pin_001", "coords": [1.5, -2.0, 4.25]},
            {"id": "pin_002", "coords": [0.0, 0.0, 10.0]},
        ],
    }

    target = tmp_path / "sample.yaml"
    dump_yaml_file(target, sample)
    loaded = load_yaml_file(target)

    assert loaded["version"] == "0.1"
    assert loaded["project"]["name"] == "Smart Air Monitor"
    assert loaded["agents"] == ["claude", "codex", "antigravity"]
    assert loaded["parameters"]["case_height_mm"]["value"] == 24.0
    assert loaded["parameters"]["case_height_mm"]["locked_by_human"] is True
    assert loaded["parameters"]["battery_type"]["options"] == ["lipo_603450", "cell_18650"]
    assert loaded["nested_list"][0]["coords"] == [1.5, -2.0, 4.25]


def test_yaml_comments_and_scalars() -> None:
    raw = """
    # Leading comment
    flag_on: true
    flag_off: false  # inline comment
    nothing: null
    quoted: "hello: # world"
    """
    parsed = loads_yaml(raw)
    assert parsed == {
        "flag_on": True,
        "flag_off": False,
        "nothing": None,
        "quoted": "hello: # world",
    }
    assert "quoted:" in dumps_yaml(parsed)
