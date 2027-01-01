#!/usr/bin/env python3
"""Local HTTP + XeLaTeX compilation server for the LaTeX PDF Editor."""

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

PORT = 8766
XELATEX_BIN = shutil.which("xelatex") or "/Library/TeX/texbin/xelatex"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PREAMBLE = os.path.join(BASE_DIR, "preamble.tex")


class LatexServerHandler(SimpleHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        if self.path != "/api/compile":
            self.send_error(404, "Not Found")
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            self._send_json(400, {"ok": False, "error": f"Invalid JSON: {exc}"})
            return

        latex = payload.get("latex", "")
        if not latex.strip():
            self._send_json(400, {"ok": False, "error": "Empty LaTeX input"})
            return

        if "\\documentclass" not in latex and "\\begin{document}" not in latex:
            latex = (
                "\\documentclass[11pt,a4paper]{article}\n"
                "\\usepackage{amsmath,amssymb,geometry}\n"
                "\\geometry{margin=2cm}\n"
                "\\begin{document}\n"
                f"{latex}\n"
                "\\end{document}\n"
            )

        with tempfile.TemporaryDirectory() as tmpdir:
            if os.path.exists(DEFAULT_PREAMBLE):
                shutil.copy2(DEFAULT_PREAMBLE, os.path.join(tmpdir, "preamble.tex"))
                latex = re.sub(r"\\input\{[^}]*preamble\.tex\}", r"\\input{preamble.tex}", latex)

            tex_path = os.path.join(tmpdir, "main.tex")
            pdf_path = os.path.join(tmpdir, "main.pdf")
            with open(tex_path, "w", encoding="utf-8") as f:
                f.write(latex)

            runs = 2 if "\\tableofcontents" in latex else 1
            log_output = ""
            for _ in range(runs):
                proc = subprocess.run(
                    [XELATEX_BIN, "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                    cwd=tmpdir,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                log_output = (proc.stdout or "") + "\n" + (proc.stderr or "")
                if proc.returncode != 0:
                    self._send_json(200, {"ok": False, "error": "XeLaTeX compilation failed", "log": log_output[-4000:]})
                    return

            if not os.path.exists(pdf_path):
                self._send_json(200, {"ok": False, "error": "PDF file not generated", "log": log_output[-4000:]})
                return

            with open(pdf_path, "rb") as f:
                pdf_b64 = base64.b64encode(f.read()).decode("ascii")

            self._send_json(200, {"ok": True, "pdfBase64": pdf_b64})

    def _send_json(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"Serving LaTeX PDF Editor + XeLaTeX API on http://localhost:{PORT}")
    ThreadingHTTPServer(("", PORT), LatexServerHandler).serve_forever()
