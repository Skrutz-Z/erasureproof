"""A printable, self-contained rendering of a certificate."""

from __future__ import annotations

from html import escape
from typing import Any

VERDICTS = {
    "cleared": "Not recoverable by any probe",
    "cleared_with_exceptions": "Not recoverable by any probe, with records on legal hold",
    "not_cleared": "Not cleared: data is still recoverable or a step failed",
}

_CSS = """
@page { margin: 18mm }
* { box-sizing: border-box }
body { font: 15px/1.55 "Archivo", system-ui, sans-serif; color: #10242a; max-width: 820px;
  margin: 40px auto; padding: 0 24px }
h1 { font-size: 30px; line-height: 1.15; margin: 0 0 6px; letter-spacing: -.02em }
h2 { font-size: 18px; margin: 32px 0 8px }
p { margin: 0 0 8px }
.v { font-size: 18px; font-weight: 600; color: #0b5f63 }
.v.not_cleared { color: #b3174f }
table { border-collapse: collapse; width: 100% }
td, th { text-align: left; padding: 7px 12px 7px 0; border-bottom: 1px solid #d3dee0;
  vertical-align: top }
td:last-child, th:last-child { padding-right: 0 }
th { font-weight: 600 }
.n { font-variant-numeric: tabular-nums }
code { font: 12.5px ui-monospace, Menlo, Consolas, monospace; overflow-wrap: anywhere }
li { margin-bottom: 4px }
"""


def _rows(pairs: list[tuple[str, object]]) -> str:
    return "".join(
        f'<tr><th scope="row">{escape(k)}</th><td class="n">{escape(str(v))}</td></tr>'
        for k, v in pairs
    )


def _words(value: str) -> str:
    return value.replace("_", " ").capitalize()


def render(c: dict[str, Any]) -> str:
    request, records, checks = c["request"], c["records"], c["verification"]
    naive = checks["leakage_after_source_only_deletion"]
    outcome: list[tuple[str, object]] = [
        ("Probes that recovered the data", f"{checks['leaked']} of {checks['scored']}"),
        ("Residual leakage", f"{checks['residual_leakage']:.1%}"),
        ("Leakage after deleting only the source", "Not run" if naive is None else f"{naive:.1%}"),
        ("Other data still working", f"{checks['utility_retention']:.1%}"),
        ("Unrelated records changed", checks["bystander_records_changed"]),
    ]
    probes = "".join(
        f"<tr><td>{escape(_words(p['kind']))}</td><td><code>{escape(p['statement_ref'])}</code></td>"
        f"<td>{escape(_words(p['status']))}</td></tr>"
        for p in checks["probes"]
    )
    exceptions = (
        "".join(
            f"<li>{escape(e['matter'])}, {escape(e['store'])} record "
            f"<code>{escape(e['record_ref'])}</code>. {escape(e['handling'])} "
            f"Review by {escape(e['review_on'])}.</li>"
            for e in c["exceptions"]
        )
        or "<li>None</li>"
    )
    verdict = c["verdict"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Deletion certificate {escape(c["certificate_id"])}</title><style>{_CSS}</style></head><body>
<h1>Deletion certificate</h1><p class="v {escape(verdict)}">{escape(VERDICTS[verdict])}</p>
<table>{
        _rows(
            [
                ("Certificate", c["certificate_id"]),
                ("Request", request["request_id"]),
                ("Subject", request["subject_ref"]),
                ("Received", request["received_at"]),
                ("Verified", request["verified_at"]),
                ("Issued", c["issued_at"]),
                ("Issuer", c["issuer"]),
            ]
        )
    }</table>
<h2>Outcome</h2><table>{_rows(outcome)}</table>
<h2>Records handled: {records["found"]}</h2>
<table>{
        _rows(
            [(_words(k), v) for k, v in records["by_action"].items()]
            + [("Failed", records["failed"])]
        )
    }</table>
<h2>Stores searched</h2><p>{escape(", ".join(_words(s) for s in c["scope"]["stores_searched"]))}</p>
<h2>Unresolved exceptions</h2><ul>{exceptions}</ul>
<h2>Probes</h2><table><tr><th>Probe</th><th>Statement</th><th>Result</th></tr>{probes}</table>
<h2>Limitations</h2><ul>{"".join(f"<li>{escape(x)}</li>" for x in c["limitations"])}</ul>
<h2>Integrity</h2><table>{_rows([("Method", c["integrity"]["algorithm"])])}
<tr><th scope="row">SHA-256</th><td><code>{escape(c["integrity"]["sha256"])}</code></td></tr>
<tr><th scope="row">Signature</th><td><code>{escape(c["integrity"]["signature"])}</code></td></tr>
<tr><th scope="row">Public key</th><td><code>{
        escape(c["integrity"]["public_key"])
    }</code></td></tr></table>
</body></html>"""
