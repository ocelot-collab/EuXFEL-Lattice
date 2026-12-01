from importlib.resources import files

from euxfel.complist import ComponentList


def test_read_sheet_skips_units_row():
    workbook = files("euxfel.longlists") / "component_list_2026.01.21.xls"
    sheet = ComponentList(str(workbook)).get_sheet("I1toI1D")

    assert sheet[0, "NAME1"] == "STSEC.23.I1"
    assert sheet[0, "LENGTH"] == 0.0
