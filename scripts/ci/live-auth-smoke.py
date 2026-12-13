"""Check the public authentication contract through the deployed dashboard and API."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import sync_playwright

ORIGINS = {
    "staging": "https://staging.med-l.ink",
    "production": "https://med-l.ink",
}


def check(name, condition, results):
    results[name] = "passed" if condition else "failed"


def smoke(environment, expected_consent, results):
    origin = ORIGINS[environment]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(base_url=origin)
        page = context.new_page()
        page.set_default_timeout(12_000)
        with page.expect_response(lambda response: response.url == origin + "/api/auth/consent") as consent:
            navigation = page.goto("/inscription", wait_until="domcontentloaded")
        check("dashboard", navigation is not None and navigation.ok and page.url == origin + "/inscription", results)
        response = consent.value
        body = response.json()
        if expected_consent == "open":
            check("consent_open", response.status == 200 and body.get("required") is True
                  and bool(body.get("version")) and bool(body.get("text")), results)
        else:
            check("consent_closed", response.status == 503 and body.get("code") == "CONSENT_UNAVAILABLE", results)

        csrf = context.request.get("/api/auth/csrf", timeout=12_000, max_redirects=0)
        cookies = context.cookies(origin)
        token = next((cookie for cookie in cookies if cookie["name"] == "XSRF-TOKEN"), None)
        usable_cookie = token and token["value"] and token["secure"] and not token["httpOnly"]
        check("csrf_cookie", csrf.status == 204 and usable_cookie and token["sameSite"] == "Strict", results)

        if environment == "staging" and usable_cookie:
            # The reserved domain cannot receive email. These requests never create an account.
            credentials = {"email": f"medlink-smoke-{uuid4().hex}@example.invalid", "password": uuid4().hex}
            refused = context.request.post("/api/auth/login", data=credentials, timeout=12_000, max_redirects=0)
            check("login_requires_csrf", refused.status == 403
                  and refused.json().get("code") in {"FORBIDDEN", "CSRF_REJECTED"}, results)
            invalid = context.request.post(
                "/api/auth/login", data=credentials, headers={"X-XSRF-TOKEN": token["value"]},
                timeout=12_000, max_redirects=0,
            )
            check("unknown_user_rejected", invalid.status == 401
                  and invalid.json().get("code") == "INVALID_CREDENTIALS", results)

        me = context.request.get("/api/auth/me", timeout=12_000, max_redirects=0)
        check("no_authenticated_session", me.status == 401 and me.json().get("code") == "UNAUTHENTICATED", results)
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("environment", choices=ORIGINS)
    parser.add_argument("--expected-consent", choices=("open", "closed"), required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    results = {}
    try:
        smoke(args.environment, args.expected_consent, results)
    except Exception as error:
        # Playwright exception messages can contain request headers and cookies.
        results["execution"] = "failed"
        print(f"Smoke interrupted by {type(error).__name__}")
    report = json.dumps({"environment": args.environment, "expected_consent": args.expected_consent, "checks": results}, indent=2)
    args.report.write_text(report + "\n", encoding="utf-8")
    print(report)
    return 0 if results and all(value == "passed" for value in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
