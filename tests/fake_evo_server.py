"""Serves the fake Access pages on localhost for navigator tests."""
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tests import fake_cp

ROOT = Path(__file__).parent / "fake_evo"


class FakeEvo:
    def __init__(self, ems_file: Path, cp_rows=None, auto_signin=0.0, pp_inline=False, popup=-1, home_delay=0, cp_direct_ok=True, cases=None):
        self.ems_file, self.cp_rows, self.auto_signin, self.pp_inline, self.popup = ems_file, cp_rows or [], auto_signin, pp_inline, popup
        self.home_delay, self.cp_direct_ok = home_delay, cp_direct_ok
        self.cases, self.key_contacts, self.submissions, self.reject_submit = cases or [], {}, 0, False
        self.group_delay_ms, self.group_no_button, self.extra_forms, self.drop_submit = 0, False, 0, False
        outer = self

        class H(SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=str(ROOT), **k)

            def log_message(self, *a):
                pass

            def _send(self, body: bytes, ctype: str, extra=None):
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                cp = fake_cp.route_get(outer, self.path)
                if cp is not None:
                    return self._send(cp.encode(), "text/html; charset=utf-8")
                if self.path in ("/", "/index.html"):
                    html = (ROOT / "index.html").read_text().replace("{{AUTO}}", str(outer.auto_signin)).replace("{{PP_INLINE}}", "true" if outer.pp_inline else "false").replace("{{POPUP}}", str(outer.popup)).replace("{{HOME_DELAY}}", str(outer.home_delay))
                    return self._send(html.encode(), "text/html")
                if self.path.split("?")[0] == "/cp.html":
                    html = (ROOT / "cp.html").read_text().replace("{{CP_DIRECT_OK}}", "true" if outer.cp_direct_ok else "false")
                    return self._send(html.encode(), "text/html")
                if self.path.startswith("/auth/"):
                    return self._send((ROOT / self.path.lstrip("/").split("?")[0]).read_bytes(), "text/html")
                if self.path.endswith(".aspx"):
                    return self._send((ROOT / self.path.lstrip("/")).read_bytes(), "text/html")
                if self.path.startswith("/rest/v3/visits/_lite"):
                    if self.headers.get("Authorization") != "Bearer fake-token" or self.headers.get("X-Client-Type") != "UI":
                        self.send_response(401); self.end_headers(); return
                    return self._send(json.dumps({"results": outer.cp_rows}).encode(), "application/json")
                return super().do_GET()

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                if self.path == "/submit_form":
                    outer.submissions += 1
                    case_id, rows = fake_cp.parse_submit(body)
                    if outer.reject_submit:
                        html = fake_cp.form_page(case_id, rows, "/submit_form").replace("<body>", "<body><div class='alert'>Error</div>", 1)
                        return self._send(html.encode(), "text/html; charset=utf-8")
                    if not outer.drop_submit:
                        outer.key_contacts[case_id] = rows
                    self.send_response(303)
                    self.send_header("Location", f"/case_data_group?caseId={case_id}&serviceDataGroupId=3140")
                    self.end_headers(); return
                if self.path == "/export":
                    return self._send(outer.ems_file.read_bytes(),
                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                      {"Content-Disposition": 'attachment; filename="EMSAnalysis.xlsx"'})
                self.send_response(404); self.end_headers()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
