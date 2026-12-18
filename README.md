# OpenCode PDF Reader

A local, read-only MCP server that extracts PDF text, filled form fields, and
OCR text for OpenCode and other MCP clients. The server does not upload files.

## Requirements

- Python 3.10 or later
- Tesseract OCR with German and English language data for scanned PDFs

## Install

Create a virtual environment and install the pinned dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On Linux or macOS:

```sh
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

Install Tesseract separately and ensure its German (`deu`) and English (`eng`)
language data are available to PyMuPDF for OCR.

## Run

Run the server from the directory containing the PDFs you want to read:

```sh
python server.py
```

The MCP server uses standard input/output (`stdio`). Configure your MCP client
to launch `server.py` with the Python interpreter in the virtual environment.
The server can read PDFs only within its startup working directory.

## Behavior and limits

- Reads up to 5 pages per request and 4,000 characters per page.
- Accepts PDF files up to 25 MiB.
- Includes filled form-field values and visible checkbox/radio selections.
- Uses local OCR for image-based pages when Tesseract data is available.
- Does not modify PDFs or provide shell, write, or network tools.

Extracted text is returned to the connected MCP client and may be provided to
its configured model. Local file processing does not by itself guarantee that
the client or model keeps that text local; review the client's model and data
handling configuration before using confidential documents.

## Tests

```sh
python -m pytest -q
```

## License

This project is distributed under the GNU Affero General Public License v3.0
(AGPL-3.0). PyMuPDF is also available under AGPL-3.0 or a
commercial license; see its documentation for the applicable terms.
