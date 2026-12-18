import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

HERE = Path(__file__).parent


@pytest.fixture
def reader(tmp_path, monkeypatch):
    fastmcp = types.ModuleType("mcp.server.fastmcp")

    class FakeMCP:
        def __init__(self, *_):
            pass

        def tool(self):
            return lambda function: function

    fastmcp.FastMCP = FakeMCP
    for name, module in (("mcp", types.ModuleType("mcp")), ("mcp.server", types.ModuleType("mcp.server")),
                         ("mcp.server.fastmcp", fastmcp)):
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.syspath_prepend(str(HERE))
    monkeypatch.delitem(sys.modules, "server", raising=False)
    import server

    monkeypatch.setattr(server, "ROOT", tmp_path.resolve())
    return server


def make_form(path, filled=True):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Synthetisches Formular", fontsize=12)
    for index, (name, kind) in enumerate((("Nachname", pymupdf.PDF_WIDGET_TYPE_TEXT),
                                          ("Ort", pymupdf.PDF_WIDGET_TYPE_TEXT),
                                          ("Bestaetigt", pymupdf.PDF_WIDGET_TYPE_CHECKBOX),
                                          ("Nicht gesetzt", pymupdf.PDF_WIDGET_TYPE_CHECKBOX))):
        widget = pymupdf.Widget()
        widget.field_name = name
        widget.field_type = kind
        widget.rect = pymupdf.Rect(50, 100 + index * 30, 250, 120 + index * 30)
        if kind == pymupdf.PDF_WIDGET_TYPE_TEXT and filled and name == "Nachname":
            widget.field_value = "Mustermann"
        if kind == pymupdf.PDF_WIDGET_TYPE_CHECKBOX and filled and name == "Bestaetigt":
            widget.field_value = True
        page.add_widget(widget)
    doc.save(path)
    doc.close()


def test_text_values_and_checkbox_are_listed_before_page_text(reader, tmp_path):
    pdf = tmp_path / "formular.pdf"
    make_form(pdf)
    result = reader.pdf_lesen("formular.pdf")
    assert "(inkl. Formularfelder)" in result
    assert "[Ausgefüllte Formularfelder]" in result
    assert "Nachname: Mustermann" in result
    assert "Bestaetigt: angekreuzt" in result
    assert "Synthetisches Formular" in result
    assert result.index("Mustermann") < result.index("Synthetisches Formular")
    assert "Nicht gesetzt" not in result
    assert "Ort:" not in result


def test_empty_form_has_no_field_section(reader, tmp_path):
    make_form(tmp_path / "leer.pdf", filled=False)
    result = reader.pdf_lesen("leer.pdf")
    assert "[Ausgefüllte Formularfelder]" not in result
    assert "Synthetisches Formular" in result


def widget(kind, value, name="Feld", state=None, label=None, xref=0):
    return SimpleNamespace(field_type_string=kind, field_value=value, field_name=name,
                           field_label=label, on_state=lambda: state, xref=xref)


def page_with(*widgets, appearance=None):
    appearance = appearance or {}
    parent = SimpleNamespace(xref_get_key=lambda xref, key: appearance.get(xref, ("null", "null")))
    return SimpleNamespace(widgets=lambda: iter(widgets), parent=parent)


def test_radio_group_reports_only_selected_option(reader):
    page = page_with(
        widget("RadioButton", "weiblich", "Geschlecht", state="männlich"),
        widget("RadioButton", "weiblich", "Geschlecht", state="weiblich"),
        widget("Signature", "x", "Unterschrift"),
        widget("Button", "x", "Drucken"),
        widget("ListBox", ["a", "b"], "Auswahl", label="Meine Auswahl"),
    )
    assert reader.formularfelder(page) == ["Geschlecht: weiblich", "Meine Auswahl: a, b"]


def test_selection_only_in_appearance_state_is_found(reader):
    page = page_with(
        widget("RadioButton", "Off", "Staatsangehörigkeit", xref=1),
        widget("RadioButton", "Off", "Staatsangehörigkeit", xref=2),
        widget("RadioButton", "Off", "Staatsangehörigkeit", xref=3),
        appearance={1: ("name", "/Off"), 2: ("name", "/anderer#20Staat"), 3: ("name", "/Off")},
    )
    assert reader.formularfelder(page) == ["Staatsangehörigkeit: anderer Staat"]


def test_checkbox_selection_without_field_value_is_found(reader, tmp_path):
    pdf = tmp_path / "ohne-wert.pdf"
    make_form(pdf)
    with pymupdf.open(pdf) as document:
        for item in document[0].widgets():
            if item.field_name == "Bestaetigt":
                document.xref_set_key(item.xref, "V", "null")
        document.saveIncr()
    with pymupdf.open(pdf) as document:
        checkbox = next(item for item in document[0].widgets() if item.field_name == "Bestaetigt")
        assert checkbox.field_value in (None, "", False, "Off")
        assert reader.formularfelder(document[0]) == ["Nachname: Mustermann", "Bestaetigt: angekreuzt"]


def test_long_values_are_shortened_and_field_count_is_capped(reader):
    lang = reader.formularfelder(page_with(widget("Text", "x" * 2000, "Lang")))
    assert len(lang[0]) <= reader.MAX_FIELD_NAME_CHARS + reader.MAX_FIELD_VALUE_CHARS + 2
    viele = [widget("Text", str(i), f"Feld {i}") for i in range(reader.MAX_FORM_FIELDS + 5)]
    zeilen = reader.formularfelder(page_with(*viele))
    assert len(zeilen) == reader.MAX_FORM_FIELDS + 1
    assert "nicht angezeigt" in zeilen[-1]


def test_broken_widget_api_does_not_break_reading(reader):
    def kaputt():
        raise RuntimeError("kaputt")

    assert reader.formularfelder(SimpleNamespace(widgets=kaputt)) == []
