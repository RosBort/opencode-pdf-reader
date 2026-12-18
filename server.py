import re
from pathlib import Path

import pymupdf
from mcp.server.fastmcp import FastMCP


ROOT = Path.cwd().resolve()
MAX_SIZE = 25 * 1024 * 1024
MAX_PAGES = 5
MAX_CHARS_PER_PAGE = 4000
MAX_FORM_FIELDS = 200
MAX_FIELD_NAME_CHARS = 120
MAX_FIELD_VALUE_CHARS = 500
CHECKED_STATES = {"yes", "on", "true", "1", "ja", "x"}

mcp = FastMCP("Lokaler PDF-Leser")


def _kurz(text, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _pdf_name(name: str) -> str:
    daten = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), name.lstrip("/").encode("utf-8"))
    return daten.decode("utf-8", errors="replace")


def _darstellungszustand(page, widget):
    """Sichtbarer Zustand eines Kästchens (/AS); None, wenn er nicht lesbar ist.

    Bei manchen Formularen steht die Auswahl nur hier und nicht im Feldwert.
    """
    try:
        art, wert = page.parent.xref_get_key(widget.xref, "AS")
    except Exception:
        return None
    return _pdf_name(wert) if art == "name" else None


def formularfelder(page) -> list[str]:
    """Liefert ausgefüllte Formularfelder einer Seite als 'Feld: Wert'.

    Seitentext enthält die Auswahl von Kästchen und Radiobuttons nicht zuverlässig; sie steht
    in den Feldern. Leere Felder, nicht angekreuzte Kästchen, Schaltflächen und Signaturfelder
    werden ausgelassen.
    """
    try:
        widgets = list(page.widgets() or [])
    except Exception:
        return []
    zeilen, gesehen = [], set()
    for widget in widgets:
        art = widget.field_type_string
        if art in ("Signature", "Button"):
            continue
        wert = widget.field_value
        if isinstance(wert, (list, tuple)):
            wert = ", ".join(str(eintrag) for eintrag in wert)
        if art in ("CheckBox", "RadioButton"):
            sichtbar = _darstellungszustand(page, widget)
            if sichtbar is not None:
                if sichtbar.lower() == "off":
                    continue
                wert = sichtbar
            else:
                if wert is None or wert is False or str(wert).strip().lower() in ("", "off", "false", "0"):
                    continue
                zustand = widget.on_state()
                if art == "RadioButton" and zustand not in (None, True) and str(zustand) != str(wert):
                    continue
            if wert is True or str(wert).strip().lower() in CHECKED_STATES:
                wert = "angekreuzt"
        elif wert is None or not str(wert).strip():
            continue
        name = widget.field_label or widget.field_name or "Feld"
        zeile = f"{_kurz(name, MAX_FIELD_NAME_CHARS)}: {_kurz(wert, MAX_FIELD_VALUE_CHARS)}"
        if zeile not in gesehen:
            gesehen.add(zeile)
            zeilen.append(zeile)
        if len(zeilen) >= MAX_FORM_FIELDS:
            zeilen.append(f"[Weitere Felder ab {MAX_FORM_FIELDS} nicht angezeigt]")
            break
    return zeilen


@mcp.tool()
def pdf_lesen(pfad: str, erste_seite: int = 1, seitenzahl: int = 1, zeichen_offset: int = 0) -> str:
    """Liest Text, ausgefüllte Formularfelder und lokale OCR aus einem PDF im aktuellen Projekt, mit Seitennummern.

    pfad ist ein absoluter oder zum Projekt relativer PDF-Dateipfad.
    erste_seite beginnt bei 1; seitenzahl ist zwischen 1 und 5.
    zeichen_offset ermöglicht das Weiterlesen gekürzter Seiten.
    Ausgefüllte Formularfelder stehen vor dem Seitentext im Abschnitt [Ausgefüllte Formularfelder].
    """
    if not 1 <= seitenzahl <= MAX_PAGES or erste_seite < 1 or zeichen_offset < 0:
        raise ValueError("Erste Seite muss >= 1, Seitenzahl zwischen 1 und 5 und Offset >= 0 sein.")

    target = Path(pfad)
    if not target.is_absolute():
        target = ROOT / target
    target = target.resolve(strict=True)
    if not target.is_relative_to(ROOT) or target.suffix.lower() != ".pdf":
        raise ValueError("Nur PDF-Dateien innerhalb des aktuellen Projekts sind erlaubt.")
    if not target.is_file() or target.stat().st_size > MAX_SIZE:
        raise ValueError("Die Datei muss ein PDF mit maximal 25 MiB sein.")

    results = []
    with pymupdf.open(target) as document:
        if not document.is_pdf or document.needs_pass:
            raise ValueError("Die Datei ist kein lesbares, unverschlüsseltes PDF.")
        if erste_seite > document.page_count:
            raise ValueError(f"Das PDF hat nur {document.page_count} Seiten.")

        end = min(erste_seite - 1 + seitenzahl, document.page_count)
        for index in range(erste_seite - 1, end):
            page = document[index]
            text = page.get_text(sort=True).strip()
            used_ocr = False
            if page.get_images() or not text:
                tessdata = pymupdf.get_tessdata()
                if not tessdata:
                    raise RuntimeError(f"OCR für Seite {index + 1} nicht verfügbar: Tesseract-Daten fehlen.")
                textpage = page.get_textpage_ocr(language="deu+eng", dpi=200, full=False, tessdata=tessdata)
                text = page.get_text(textpage=textpage, sort=True).strip()
                used_ocr = True
            felder = formularfelder(page)
            if felder:
                text = "[Ausgefüllte Formularfelder]\n" + "\n".join(felder) + "\n\n[Seitentext]\n" + text
            end_offset = zeichen_offset + MAX_CHARS_PER_PAGE
            suffix = f"\n[Fortsetzung ab zeichen_offset={end_offset}]" if len(text) > end_offset else ""
            hinweise = (" (inkl. OCR)" if used_ocr else "") + (" (inkl. Formularfelder)" if felder else "")
            results.append(
                f"--- Seite {index + 1}{hinweise} ---\n"
                f"{text[zeichen_offset:end_offset]}{suffix}"
            )

        return f"PDF: {target.name}; Seiten: {document.page_count}\n" + "\n\n".join(results)


if __name__ == "__main__":
    mcp.run(transport="stdio")
