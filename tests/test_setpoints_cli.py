import yaml
from click.testing import CliRunner

from euxfel.cli import main


def _run(command, *args):
    result = CliRunner().invoke(
        main,
        ["setpoints", command, "--target", "I1D", *map(str, args)],
        catch_exceptions=False,
    )
    assert result.exit_code == 0, result.output
    return result.stdout


def test_apply_and_export_stack_in_command_line_order(tmp_path):
    base = tmp_path / "base.txt"
    first = tmp_path / "first.yaml"
    last = tmp_path / "last.yaml"
    base.write_text("QI.7.I1 -0.600000\nQI.8.I1 0.700000")
    first.write_text("elements:\n  QI.7.I1: -0.65\n")
    last.write_text("elements:\n  QI.55.I1: {k1l: -0.68}\n")

    _run("apply", base, first, last)
    output = _run("to-sascha", base, first, last, "--like", base)
    assert output.strip() == "QI.7.I1 -0.680000\nQI.8.I1 0.700000"


def test_dump_preserves_only_the_supplied_settings_including_matching(tmp_path):
    source = tmp_path / "optics.txt"
    output = tmp_path / "optics.yaml"
    source.write_text("QI.1.I1 -0.053430\nQI.7.I1 -0.600000")

    _run("dump", "--from-sascha", source, "-o", output)
    data = yaml.safe_load(output.read_text())
    assert data["matching"] == {"QI.1.I1": -0.05343}
    assert data["elements"] == {"QI.7.I1": -0.6}
    assert "knobs" not in data
    assert _run("diff", source, output).strip() == "No differences."


def test_dump_can_convert_supply_values_to_named_magnets(tmp_path):
    source = tmp_path / "input.txt"
    source.write_text("QI.7.I1 -0.600000")
    text = _run("dump", "--from-sascha", source, "--by-element")
    assert yaml.safe_load(text)["elements"] == {
        "QI.55.I1": {"k1l": -0.6, "unit": "rad/m"}
    }
