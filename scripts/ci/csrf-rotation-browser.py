"""Drive the actual dashboard client and Spring API against a disposable loopback stack."""
import argparse
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

CLIENT = Path(__file__).resolve().parents[2] / "src/shared/api/apiClient.ts"
TRANSPILE = """
const fs = require('node:fs');
const ts = require('typescript');
const source = fs.readFileSync(process.argv[1], 'utf8');
process.stdout.write(ts.transpileModule(source, {compilerOptions: {
  module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022,
}}).outputText);
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    if origin.scheme != "http" or origin.hostname not in {"localhost", "127.0.0.1"} or not origin.port:
        parser.error("Use the disposable loopback API origin")
    username = os.environ["MEDLINK_CSRF_TEST_EMAIL"]
    password = os.environ["MEDLINK_CSRF_TEST_PASSWORD"]
    client_code = subprocess.run(["node", "-e", TRANSPILE, str(CLIENT)], capture_output=True,
                                 text=True, check=True, cwd=CLIENT.parents[3]).stdout
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.route(f"{args.origin}/_csrf-test-client.mjs", lambda route: route.fulfill(
            status=200, content_type="text/javascript", body=client_code,
        ))
        page.goto(args.origin + "/livez")
        results = page.evaluate("""async ({ username, password }) => {
            const { apiFetch } = await import('/_csrf-test-client.mjs');
            const network = window.fetch.bind(window);
            const csrfToken = () => document.cookie.split('; ')
                .find(value => value.startsWith('XSRF-TOKEN='))?.split('=')[1];
            await network('/api/auth/csrf');
            const initial = csrfToken();
            const target = '/api/auth/verify-email/resend';
            let release, waiting, settled, complete;
            const gate = new Promise(resolve => { release = resolve });
            const bothWaiting = new Promise(resolve => { waiting = resolve });
            const bothSettled = new Promise(resolve => { complete = resolve });
            const writes = [];
            let rejected = 0;
            window.fetch = async (url, options) => {
              if (url !== target) return network(url, options);
              const index = writes.push({ token: options.headers['X-XSRF-TOKEN'] }) - 1;
              if (index < 2) {
                if (writes.length === 2) waiting();
                await gate;
              }
              const response = await network(url, options);
              writes[index].status = response.status;
              if (index < 2) {
                writes[index].code = (await response.clone().json()).code;
                if (++rejected === 2) complete();
                await bothSettled;
              }
              return response;
            };
            const pending = Promise.allSettled([
              apiFetch('/auth/verify-email/resend', { method: 'POST', body: { email: 'retry-one@example.invalid' } }),
              apiFetch('/auth/verify-email/resend', { method: 'POST', body: { email: 'retry-two@example.invalid' } }),
            ]);
            await bothWaiting;
            const login = await network('/api/auth/login', { method: 'POST',
              headers: { 'Content-Type': 'application/json', 'X-XSRF-TOKEN': initial },
              body: JSON.stringify({ email: username, password }),
            });
            const cookieExpired = !csrfToken();
            const authenticated = (await network('/api/auth/me')).status === 200;
            release();
            settled = await pending;
            window.fetch = network;
            const logout = await network('/api/auth/logout', { method: 'POST', headers: { 'X-XSRF-TOKEN': csrfToken() } });
            return {
              authenticated: login.status === 200 && authenticated,
              cookieExpired,
              bothRejected: writes.slice(0, 2).every(write => write.token === initial
                && write.status === 403 && write.code === 'CSRF_REJECTED'),
              bothReplayed: writes.length === 4 && writes.slice(2).every(write => write.token
                && write.token !== initial && write.status === 202)
                && settled.every(result => result.status === 'fulfilled'),
              loggedOut: logout.status === 204 && !csrfToken() && (await network('/api/auth/me')).status === 401,
            };
        }""", {"username": username, "password": password})
        browser.close()
    print(results)
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
