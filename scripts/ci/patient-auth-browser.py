"""Exercise the production Dashboard bundle and real API through a loopback proxy."""
import base64
import functools
import hmac
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import http.client
import json
import os
from pathlib import Path
import re
import sys
from threading import Thread
from time import monotonic, sleep, time
from traceback import extract_tb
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
        except (BrokenPipeError, ConnectionResetError):
            # Route transitions can cancel an in-flight read.
            pass
        finally:
            conn.close()


def mail_token(mailbox, email, route):
    deadline = monotonic() + 20
    link = re.compile(re.escape(route) + r"[?]token=([A-Za-z0-9_-]+)")
    while monotonic() < deadline:
        with urlopen(mailbox + "/api/v1/search?query=" + quote("to:" + email), timeout=5) as response:
            messages = json.load(response)["messages"]
        for message in messages:
            if any(entry["Address"] == email for entry in message["To"]):
                with urlopen(mailbox + "/api/v1/message/" + message["ID"], timeout=5) as response:
                    match = link.search(json.load(response)["Text"])
                    if match:
                        return match[1]
        sleep(0.2)
    raise AssertionError("Expected synthetic account email was missing")


def sign_in(page, origin, email, password, destination="/patient"):
    page.goto(origin + "/connexion")
    page.locator("input[type=email]").fill(email)
    page.locator("input[type=password]").fill(password)
    page.get_by_role("button", name="Se connecter").click()
    page.wait_for_url(origin + destination)


def recover_password(browser, origin, mailbox, email):
    context = browser.new_context()
    try:
        page = context.new_page()
        page.goto(origin + "/connexion")
        page.get_by_role("link", name="Mot de passe oublié ?").click()
        page.wait_for_url(origin + "/mot-de-passe-oublie")
        # The lazy transition can leave the login form visible while recovery loads.
        field = page.locator("#recovery-email")
        field.fill(email)
        assert field.evaluate("(input) => input.checkValidity()"), "Browser refused the synthetic address"
        with page.expect_response(lambda response: response.url.endswith("/api/auth/password/forgot")) as requested:
            field.press("Enter")
        assert requested.value.status == 202, f"password recovery request HTTP {requested.value.status}"
        expect(page.get_by_text("Si un compte éligible correspond à cette adresse", exact=False)).to_be_visible()
        token = mail_token(mailbox, email, "reinitialiser-mot-de-passe")
        page.goto(origin + "/reinitialiser-mot-de-passe?token=" + token)
        password = f"Synthetic-Recovery1-{uuid4()}!"
        page.locator("#recovery-password").fill(password)
        page.locator("#recovery-confirmation").fill(password)
        with page.expect_response(lambda response: response.url.endswith("/api/auth/password/reset")) as reset:
            page.get_by_role("button", name="Modifier le mot de passe").click()
        assert reset.value.status == 204, f"password reset HTTP {reset.value.status}"
        expect(page.get_by_text("Votre mot de passe a été modifié.", exact=True)).to_be_visible()
        return password
    finally:
        context.close()


def totp(secret, clock_offset):
    timestamp = time() + clock_offset
    if timestamp % 30 >= 27:
        sleep(31 - timestamp % 30)
        timestamp = time() + clock_offset
    padded = secret + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded)
    counter = int(timestamp // 30).to_bytes(8, "big")
    digest = hmac.digest(key, counter, "sha1")
    index = digest[-1] & 15
    value = int.from_bytes(digest[index:index + 4], "big") & 0x7fffffff
    return f"{value % 1000000:06d}"


def exercise_professional(browser, origin, mailbox, email, home, private_route, other_role, clock_offset):
    context = browser.new_context()
    try:
        page = context.new_page()
        password = f"Synthetic-Activation1-{uuid4()}!"
        activation = mail_token(mailbox, email, "activer-compte")
        page.goto(origin + "/activer-compte?token=" + activation)
        page.get_by_label("Mot de passe", exact=True).fill(password)
        page.get_by_label("Confirmez le mot de passe", exact=True).fill(password)
        with page.expect_response(lambda answer: answer.url.endswith("/api/auth/account/activate")) as activated:
            page.get_by_role("button", name="Activer mon compte").click()
        assert activated.value.status == 204, f"activation HTTP {activated.value.status}"

        sign_in(page, origin, email, password, "/double-authentification")
        expect(page.get_by_role("heading", name="Configurez votre application")).to_be_visible()
        assert page.request.get(origin + "/api/auth/me").status == 401, "MFA pending opened a session"
        setup = mail_token(mailbox, email, "configurer-code")
        page.goto(origin + "/configurer-code?token=" + setup)
        expect(page.get_by_role("img", name=re.compile("QR code à scanner"))).to_be_visible()
        key = page.get_by_text("Clé à saisir à la main :", exact=True).locator("xpath=following-sibling::p[1]")
        secret = key.inner_text().replace(" ", "")
        page.get_by_label("Code à 6 chiffres").fill(totp(secret, clock_offset))
        page.get_by_role("button", name="Valider").click()
        page.wait_for_url(origin + home)
        page.goto(origin + private_route)
        expect(page.get_by_role("navigation", name="Menu de l’espace")).to_be_visible()
        assert page.request.get(origin + "/api/auth/me").status == 200, "MFA did not open a session"
        page.goto(origin + other_role)
        page.wait_for_url(origin + "/acces-refuse")
        print(f"PASS {home} invitation, MFA enrolment and role isolation")
    finally:
        context.close()


def exercise(origin, mailbox):
    email = f"synthetic-browser-{uuid4()}@example.com"
    password = f"Synthetic-Browser1-{uuid4()}!"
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
        token = mail_token(mailbox, email, "verifier-email")
        page.goto(origin + "/verifier-email?token=" + token)
        expect(page.get_by_text("Votre adresse e-mail est confirmée.", exact=True)).to_be_visible()
        print("PASS email verification")
        sign_in(page, origin, email, password)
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
        new_password = recover_password(browser, origin, mailbox, email)
        assert page.request.get(origin + "/api/auth/me").status == 401, "Recovery left the old session active"
        sign_in(page, origin, email, new_password)
        print("PASS password recovery and old-session revocation")
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(origin + "/patient/rendez-vous")
        expect(page.get_by_role("heading", name="Mes rendez-vous", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile layout overflows"
        print("PASS mobile appointments layout")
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


def exercise_invitations(origin, mailbox, practitioner, staff):
    clock_offset = float(os.environ["MEDLINK_BROWSER_CLOCK"]) / 1000 - time()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        exercise_professional(browser, origin, mailbox, practitioner, "/praticien",
                              "/praticien/agenda", "/admin", clock_offset)
        exercise_professional(browser, origin, mailbox, staff, "/admin",
                              "/admin/comptes", "/praticien", clock_offset)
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
            origin = f"http://127.0.0.1:{proxy.server_port}"
            practitioner = os.getenv("MEDLINK_BROWSER_PRACTITIONER")
            staff = os.getenv("MEDLINK_BROWSER_STAFF")
            if practitioner and staff:
                exercise_invitations(origin, mailbox_url, practitioner, staff)
            else:
                exercise(origin, mailbox_url)
        except Exception as failure:
            driver = Path(__file__).resolve()
            lines = [str(frame.lineno) for frame in extract_tb(failure.__traceback__)
                     if Path(frame.filename).resolve() == driver]
            print("FAIL", type(failure).__name__, "/".join(lines), file=sys.stderr)
            sys.exit(1)
        finally:
            proxy.shutdown()
            thread.join()
