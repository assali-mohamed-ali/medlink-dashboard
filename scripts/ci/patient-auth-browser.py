"""Exercise the production Dashboard bundle and real API through a loopback proxy."""
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import http.client
import json
import os
from pathlib import Path
import re
import sys
from threading import Thread
from urllib.parse import quote, urlsplit
from urllib.request import urlopen
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


class DashboardProxy(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path.startswith("/api/"):
            self.forward_api()
            return
        if not Path(self.translate_path(self.path)).is_file():
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        self.forward_api()

    def forward_api(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        headers = {key: value for key, value in self.headers.items()
                   if key.lower() not in {"connection", "accept-encoding", "content-length"}}
        conn = http.client.HTTPConnection(self.server.upstream, timeout=10)
        try:
            conn.request(self.command, self.path, body, headers)
            response = conn.getresponse()
            data = response.read()
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in {"connection", "transfer-encoding", "content-length"}:
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        finally:
            conn.close()


def verification_token(mailbox, email):
    with urlopen(mailbox + "/api/v1/search?query=" + quote("to:" + email), timeout=10) as response:
        messages = json.load(response)["messages"]
    for message in messages:
        if any(entry["Address"] == email for entry in message["To"]):
            with urlopen(mailbox + "/api/v1/message/" + message["ID"], timeout=10) as response:
                match = re.search(r"verifier-email[?]token=([A-Za-z0-9_-]+)", json.load(response)["Text"])
                if match:
                    return match[1]
    raise AssertionError("Synthetic verification email was missing")


def exercise(origin, mailbox):
    email = f"synthetic-browser-{uuid4()}@example.com"
    password = "Synthetic-Browser-2026!"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(origin + "/inscription")
        for field, value in {"email": email, "password": password, "firstName": "Test",
                             "lastName": "Patient", "birthDate": "1990-04-12"}.items():
            page.locator("#" + field).fill(value)
        page.get_by_role("checkbox").check()
        with page.expect_response(lambda response: response.url.endswith("/api/auth/register")) as registration:
            page.get_by_role("button", name="Créer mon compte patient").click()
        assert registration.value.status == 201, f"registration HTTP {registration.value.status}"
        expect(page.get_by_role("heading", name="Vérifiez votre boîte mail")).to_be_visible()
        print("PASS registration")
        token = verification_token(mailbox, email)
        page.goto(origin + "/verifier-email?token=" + token)
        expect(page.get_by_text("Votre adresse e-mail est confirmée.", exact=True)).to_be_visible()
        print("PASS email verification")
        page.goto(origin + "/connexion")
        page.locator("input[type=email]").fill(email)
        page.locator("input[type=password]").fill(password)
        page.get_by_role("button", name="Se connecter").click()
        page.wait_for_url(origin + "/patient")
        expect(page.get_by_role("main")).to_be_visible()
        print("PASS patient sign-in and dashboard access")
        page.reload()
        page.wait_for_url(origin + "/patient")
        expect(page.get_by_role("navigation", name="Menu de l’espace")).to_be_visible()
        print("PASS restored session after refresh")
        page.goto(origin + "/patient/rendez-vous")
        expect(page.get_by_role("heading", name="Mes rendez-vous", exact=True)).to_be_visible()
        print("PASS protected appointments page")
        page.goto(origin + "/admin")
        page.wait_for_url(origin + "/acces-refuse")
        print("PASS foreign role route denied")
        result = page.evaluate("""async () => {
            await fetch('/api/auth/csrf');
            const token = document.cookie.split('; ').find(row => row.startsWith('XSRF-TOKEN=')).split('=')[1];
            const logout = await fetch('/api/auth/logout', {method: 'POST', headers: {'X-XSRF-TOKEN': token}});
            return [logout.status, (await fetch('/api/auth/me')).status];
        }""")
        assert result == [204, 401], "Logout did not revoke the session"
        page.goto(origin + "/patient")
        page.wait_for_url("**/connexion**")
        print("PASS logout and anonymous route rejection")
        browser.close()


if __name__ == "__main__":
    api = urlsplit(sys.argv[1])
    mailbox_url = sys.argv[2]
    for target in (api, urlsplit(mailbox_url)):
        if target.scheme != "http" or target.hostname not in {"127.0.0.1", "localhost"} or not target.port:
            raise SystemExit("Use the disposable loopback API and Mailpit URLs")
    configured = functools.partial(DashboardProxy, directory=os.environ["MEDLINK_DASHBOARD_DIST"])
    with ThreadingHTTPServer(("127.0.0.1", 0), configured) as proxy:
        proxy.upstream = api.netloc
        thread = Thread(target=proxy.serve_forever, daemon=True)
        thread.start()
        try:
            exercise(f"http://127.0.0.1:{proxy.server_port}", mailbox_url)
        except Exception as failure:
            print("FAIL", type(failure).__name__, sys.exc_info()[2].tb_next.tb_lineno, file=sys.stderr)
            sys.exit(1)
        finally:
            proxy.shutdown()
            thread.join()
