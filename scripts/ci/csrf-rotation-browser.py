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
        context = browser.new_context()
        page = context.new_page()
        other = context.new_page()
        context.route(f"{args.origin}/_csrf-test-client.mjs", lambda route: route.fulfill(
            status=200, content_type="text/javascript", body=client_code,
        ))
        for tab in (page, other):
            tab.goto(args.origin + "/livez")
            tab.evaluate("""async () => {
              window.originalFetch = window.fetch.bind(window);
              window.api = (await import('/_csrf-test-client.mjs')).apiFetch;
              window.token = () => document.cookie.split('; ')
                .find(value => value.startsWith('XSRF-TOKEN='))?.split('=')[1];
              window.rotateCsrf = async () => {
                document.cookie = 'XSRF-TOKEN=; Max-Age=0; Path=/';
                const response = await fetch('/api/auth/csrf');
                if (response.status !== 204 || !token()) throw Error('CSRF bootstrap failed');
              };
            }""")

        def login(tab, email):
            tab.evaluate("""([email, password]) => api('/auth/login', {
              method: 'POST', body: { email, password }
            })""", [email, password])

        login(page, username)
        same_context = page.evaluate("""async () => {
          await rotateCsrf();
          const initial = token();
          const network = window.fetch.bind(window);
          const target = '/api/auth/verify-email/resend';
          let release;
          const gate = new Promise(resolve => { release = resolve });
          let waiting;
          const bothWaiting = new Promise(resolve => { waiting = resolve });
          const writes = [];
          window.fetch = async (url, options) => {
            if (url !== target) return network(url, options);
            const attempt = { token: options.headers['X-XSRF-TOKEN'] };
            const first = writes.push(attempt) <= 2;
            if (first) {
              if (writes.length === 2) waiting();
              await gate;
            }
            const response = await network(url, options);
            attempt.status = response.status;
            if (first) attempt.code = (await response.clone().json()).code;
            return response;
          };
          const writesDone = Promise.allSettled(['one', 'two'].map(name =>
            api('/auth/verify-email/resend', {
              method: 'POST', body: { email: name + '@example.invalid' }
            })));
          await bothWaiting;
          await rotateCsrf();
          release();
          const settled = await writesDone;
          window.fetch = network;
          return writes.length === 4 && writes.slice(0, 2).every(write =>
            write.token === initial && write.status === 403 && write.code === 'CSRF_RETRY_SAME_CONTEXT')
            && writes.slice(2).every(write => write.token !== initial && write.status === 202)
            && settled.every(result => result.status === 'fulfilled');
        }""")

        page.evaluate("""() => {
          const network = window.fetch.bind(window);
          let release, rejected;
          const gate = new Promise(resolve => { release = resolve });
          window.replayDenied = new Promise(resolve => { rejected = resolve });
          window.releaseReplay = release;
          window.attempts = [];
          window.fetch = async (url, options) => {
            if (url !== '/api/auth/logout') return network(url, options);
            const first = attempts.length === 0;
            const attempt = { context: options.headers['X-MedLink-Write-Context'] };
            attempts.push(attempt);
            if (first) await rotateCsrf();
            const response = await network(url, options);
            attempt.status = response.status;
            attempt.code = (await response.clone().json()).code;
            if (first) {
              rejected(attempt.code);
              await gate;
            }
            return response;
          };
          window.pending = api('/auth/logout', { method: 'POST' }).then(
            () => 'executed', error => error.code
          );
        }""")
        retryable_denial = page.evaluate("replayDenied") == "CSRF_RETRY_SAME_CONTEXT"
        other.evaluate("api('/auth/logout', { method: 'POST' })")
        login(other, os.environ["MEDLINK_CSRF_REPLACEMENT_EMAIL"])
        other.evaluate("rotateCsrf()")
        page.evaluate("releaseReplay()")
        cross_account = page.evaluate("""async () => {
          const denied = await pending;
          window.fetch = originalFetch;
          return denied === 'AUTH_CONTEXT_CHANGED' && attempts.length === 2
            && attempts[0].context === attempts[1].context
            && attempts[1].status === 403 && (await fetch('/api/auth/me')).status === 200;
        }""")
        def delayed_logout(transition, expected_session):
            page.evaluate("""() => {
              let waiting, release;
              const gate = new Promise(resolve => { release = resolve });
              window.writeWaiting = new Promise(resolve => { waiting = resolve });
              window.releaseWrite = release;
              window.delayedAttempts = 0;
              window.fetch = async (url, options) => {
                if (url === '/api/auth/logout') {
                  delayedAttempts++;
                  waiting();
                  await gate;
                }
                return originalFetch(url, options);
              };
              window.delayedWrite = api('/auth/logout', { method: 'POST' }).then(
                () => 'executed', error => error.code
              );
            }""")
            page.evaluate("writeWaiting")
            transition()
            page.evaluate("releaseWrite()")
            return page.evaluate("""async expected => {
              const result = await delayedWrite;
              window.fetch = originalFetch;
              return result === 'AUTH_CONTEXT_CHANGED' && delayedAttempts === 1
                && (await fetch('/api/auth/me')).status === expected;
            }""", expected_session)

        logged_out_while_pending = delayed_logout(
            lambda: other.evaluate("api('/auth/logout', { method: 'POST' })"), 401)
        anonymous_to_authenticated = delayed_logout(
            lambda: login(other, os.environ["MEDLINK_CSRF_REPLACEMENT_EMAIL"]), 200)
        ordinary_multipart_refusal = page.evaluate("""async () => {
          const target = '/patients/00000000-0000-4000-8000-000000000001/documents';
          const body = new FormData();
          body.append('file', new Blob(['synthetic document']), 'synthetic.pdf');
          let attempts = 0;
          let formEncoded = false;
          window.fetch = (url, options) => {
            if (url === '/api' + target) {
              attempts++;
              formEncoded = options.body instanceof FormData && !options.headers['Content-Type'];
            }
            return originalFetch(url, options);
          };
          try {
            await api(target, { method: 'POST', body });
            return false;
          } catch (error) {
            return error.code === 'FORBIDDEN' && error.status === 403 && attempts === 1 && formEncoded;
          } finally {
            window.fetch = originalFetch;
          }
        }""")
        results = dict(same_session_replays=same_context, retryable_denial=retryable_denial,
                       replacement_session_preserved=cross_account,
                       logout_while_pending=logged_out_while_pending,
                       anonymous_transition=anonymous_to_authenticated,
                       ordinary_multipart_refusal=ordinary_multipart_refusal)
        browser.close()
    print(results)
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
