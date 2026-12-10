<p align="center">
  <img src="docs/screenshots/banner.svg" alt="MedLink: health portal across three clinics, React web front" width="100%">
</p>

<p align="center">
  <a href="https://github.com/assali-mohamed-ali/medlink-dashboard/actions/workflows/ci.yml"><img src="https://github.com/assali-mohamed-ali/medlink-dashboard/actions/workflows/ci.yml/badge.svg?branch=master" alt="CI"></a>
  <a href="https://github.com/assali-mohamed-ali/medlink-dashboard/actions/workflows/container-security.yml"><img src="https://github.com/assali-mohamed-ali/medlink-dashboard/actions/workflows/container-security.yml/badge.svg?branch=master" alt="Container Security"></a>
  <img src="https://img.shields.io/badge/React-19-0e5245?logo=react&logoColor=white" alt="React 19">
  <img src="https://img.shields.io/badge/TypeScript-6-0e5245?logo=typescript&logoColor=white" alt="TypeScript 6">
  <img src="https://img.shields.io/badge/Vite-8-0e5245?logo=vite&logoColor=white" alt="Vite 8">
  <img src="https://img.shields.io/badge/Node-22-0e5245?logo=nodedotjs&logoColor=white" alt="Node 22">
</p>

<p align="center">
  <a href="https://med-l.ink"><b>Production</b></a> ·
  <a href="https://staging.med-l.ink"><b>Staging</b></a> ·
  <a href="https://github.com/assali-mohamed-ali/api-MedLink"><b>API (api-MedLink)</b></a> ·
  <a href="https://medlink.youtrack.cloud"><b>YouTrack</b></a> ·
  <a href="docs/ONBOARDING.md"><b>Onboarding guide</b></a>
</p>

The React front of **MedLink**, a health portal for patients, practitioners and administrative staff across three
clinics (Sousse, Sfax, Tunis). It talks only to our API,
[api-MedLink](https://github.com/assali-mohamed-ali/api-MedLink). The interface itself is in French.

> [!IMPORTANT]
> **The browser never talks to Keycloak** and keeps no token: only an HttpOnly session cookie and the readable
> `XSRF-TOKEN` cookie. Every identity flow goes through `/api/auth/...`.

<p align="center">
  <img src="docs/screenshots/accueil.webp" alt="MedLink public home page" width="88%">
</p>

## Contents

[Overview](#overview) · [Features](#features) · [Getting started](#getting-started) · [Project structure](#project-structure) ·
[Security](#security) · [Tests and checks](#tests-and-checks) · [Release flow](#release-flow) ·
[Documentation](#documentation)

## Overview

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/patient-creneaux.webp" alt="Free slots by specialty and clinic"><br>
      <b>Patient · book an appointment</b><br>
      <sub>The week's free slots, filtered by clinic, specialty or practitioner.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/patient-rendez-vous.webp" alt="Upcoming appointments and history"><br>
      <b>Patient · my appointments</b><br>
      <sub>Upcoming and past appointments; cancel or reschedule in one click.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/praticien-agenda.webp" alt="The practitioner's weekly agenda"><br>
      <b>Practitioner · agenda across clinics</b><br>
      <sub>The practitioner's week in each clinic, their slots and occupancy rate.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/praticien-compte-rendu.webp" alt="A patient's record and a consultation report being written"><br>
      <b>Practitioner · consultation report</b><br>
      <sub>The record of a patient they see; the report is encrypted on the server.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/admin-statistiques.webp" alt="Anonymised statistics exported as CSV"><br>
      <b>Staff · anonymised statistics</b><br>
      <sub>Indicators per period, downloaded as CSV, with no personal data.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/connexion.webp" alt="Login page"><br>
      <b>Login</b><br>
      <sub>A MedLink page: the password goes to our API, never to Keycloak.</sub>
    </td>
  </tr>
</table>

<details>
<summary><b>Second factor for practitioners and staff</b></summary>
<br>
<p align="center">
  <img src="docs/screenshots/configurer-code.webp" alt="Setting up the 6-digit code with an authenticator app (QR code masked)" width="280"><br>
  <sub>Setting up the 6-digit code from the link sent by email (QR code masked here).</sub>
</p>
</details>

<sub>Screenshots of the November 2026 interface, before the V2.3 redesign (fictitious data), taken by Mohamed Ben Naima.</sub>

## Features

| Space | Entry | What it offers |
|---|---|---|
| **Public** | `/` · `/connexion` · `/inscription` · `/mot-de-passe-oublie` | home page, login, patient sign-up, forgotten password |
| **Pages linked from emails** | `/verifier-email` · `/configurer-code` · `/activer-compte` · `/reinitialiser-mot-de-passe` | verify the email address, set up the 6-digit code, activate an account created by staff, reset the password |
| **Patient** | `/patient` | free slots by clinic, specialty or practitioner; book, cancel or reschedule an appointment; reassigned appointments; results; consultation reports; documents; profile; password |
| **Practitioner** | `/praticien` | weekly agenda and slots; absences and the reassignments they cause; alerts (bell); the record and reports of patients they see; profile; password |
| **Administrative staff** | `/admin` | accounts (create, role, status, name, forced password change); clinic assignments and reassignments; booking for a patient; deletion requests; patient documents; audit journal; clinics' appointments; CSV statistics; profile; password |

Practitioners and staff log in with a password **and** a 6-digit code (TOTP). Each space is protected by role: any
other role lands on `/acces-refuse`. The pages linked from emails are part of the API contract: do not rename them.

## Getting started

**Prerequisites:** Node 22.12 or later (see `.nvmrc`; on Windows, nvm-windows or the official installer) and the API
running locally on `http://localhost:8080`.

1. **Start the API** in the `api-MedLink` repository: `scripts/setup-dev.ps1` (Windows) or `scripts/setup-dev.sh`.
   Test users: `patient.dev`, `practitioner.dev`, `staff.dev` (`@medlink.local`); the password is in the API's
   README.
2. **Start the front:**

   ```bash
   npm ci
   npm run dev      # http://localhost:3000, the port the API's emails link to
   ```

3. **Log in** at http://localhost:3000/connexion.

The dev server proxies `/api` to `http://localhost:8080`: the browser sees one origin, so there is no CORS and the
`XSRF-TOKEN` cookie stays readable. Port 3000 is the API's `APP_FRONTEND_URL` in dev, so the links in its emails
(verification, code setup, activation) open here.

> [!TIP]
> The production image together with the API, on one origin:
> `docker compose -f deploy/docker-compose.local.yml up --build -d`, then http://localhost:8090.

## Project structure

```text
src/
├── app/         wiring: the route table and the router
├── spaces/      one space per role (patient, practitioner, staff): layout and menu
├── features/    one folder per domain: API calls, types, pages, routes
│                auth · mfa · profile · slots · reassignments · my-reports · documents · agenda
│                alerts · patient-record · staff-home · accounts · audit · supervision · stats
├── pages/       pages without a domain: home, access denied, not found, error
└── shared/      no business logic: API client, error messages, URLs, UI components, styles
```

Imports go one way only, `app` → `spaces`/`pages` → `features` → `shared`, and `npm run lint` enforces it. URLs come
from `src/shared/config/paths.ts`; API calls live in a feature's `api.ts` and go through `apiFetch`.

## Security

| Rule | How |
|---|---|
| Session | only an HttpOnly cookie; nothing about the session in browser storage; the current user comes from `GET /api/auth/me` |
| CSRF | `apiFetch` echoes the `XSRF-TOKEN` cookie in `X-XSRF-TOKEN` on every write |
| Secrets | never shown or logged: passwords, TOTP codes, emailed tokens, secrets, full API responses |
| CSP `'self'` | `deploy/nginx/security-headers.conf`: no third-party script, style, font or image; the app serves everything itself |
| Image | non-root nginx (`nginx-unprivileged`, user 101), scanned by Trivy, signed with Cosign |

## Tests and checks

| Command | What it checks |
|---|---|
| `npm test` | Vitest + Testing Library: one test per API answer, every guarded page with the right role and a wrong one |
| `npm run lint` | oxlint, including the import direction between folders |
| `npm run build` | TypeScript, then the Vite build |
| `npm run check:contrast` | colour contrast of the design tokens (accessibility) |
| `npm run check:budget` | the JavaScript budget of the first visit |

Before every push: `npm ci && npm test && npm run lint && npm run build`. Install the pre-commit hook once (see
[CONTRIBUTING.md](CONTRIBUTING.md)) with `bash scripts/setup-pre-commit.sh`; CI runs every hook on the whole
repository.

## Release flow

```text
PR ──► build + Trivy + SBOM            (nothing is published)
master ──► publish to GHCR by digest, attestations, Cosign signature
staging ──► deploy to staging ──► smoke test ──► wait for the API's staging deploy
        ──► the same verified digest to production ──► smoke test     (AUTO_DEPLOY_PROD on)
```

PRs target `master`, one per epic (see [CONTRIBUTING.md](CONTRIBUTING.md)).

<details>
<summary><b>The jobs of <code>container-security.yml</code></b></summary>
<br>

| Event | Result |
|---|---|
| PR | builds the image, scans that exact image with Trivy, SBOM; nothing is published |
| Push to `master` | publishes the scanned image to GHCR by digest, attestations (provenance, SBOM), Cosign signature |
| Push to `staging` | verifies the signature, deploys to staging, smoke test, waits for the API's staging deploy |
| Then, with `AUTO_DEPLOY_PROD` (on) | deploys the **same verified digest** to production, then a smoke test |
| Push to `prod` or a `v*` tag | legacy path: production deploy from that ref |

Deployment secrets come from Vault through GitHub OIDC, with GitHub Environment secrets as a fallback. In staging
and production, the HTTPS reverse proxy (Caddy) routes `/api` to the API. Details: [deploy/README.md](deploy/README.md).

</details>

<details>
<summary><b>Sentry (optional)</b></summary>
<br>

The Sentry SDK (React) starts only if `VITE_SENTRY_DSN` is set at build time. Locally, put it in `.env.local`
(ignored by Git):

    VITE_SENTRY_DSN=https://<public-key>@o<org>.ingest.sentry.io/<project>

The DSN is public; without it, no event leaves the browser. The SDK loads in a separate chunk to stay within the
first-visit JavaScript budget; errors from the first render wait in a small queue until it has loaded.

In production, the Dockerfile and the `container-security` workflow already use the project's public DSN; the
repository variable `VITE_SENTRY_DSN` can override it. For readable stack traces in production, also set
`SENTRY_AUTH_TOKEN`, `SENTRY_ORG` and `SENTRY_PROJECT` at build time: the Vite plugin uploads the source maps, then
deletes them from `dist/`. The token is a secret. The project is in Sentry's EU region: the Dockerfile and the
workflow default to `SENTRY_URL=https://de.sentry.io`, which the repository variable `SENTRY_URL` can change. See
[deploy/README.md](deploy/README.md#sentry) and the CSP in `deploy/nginx/security-headers.conf`.

</details>

## Documentation

| Document | What is in it |
|---|---|
| [docs/ONBOARDING.md](docs/ONBOARDING.md) | the full guide: first run, architecture, how a request flows, security, roles, UI library, tests, troubleshooting |
| [docs/MANUAL-TESTING.md](docs/MANUAL-TESTING.md) | testing every flow by hand (sign-up, login, 6-digit code, spaces) |
| [deploy/README.md](deploy/README.md) | image, nginx, one origin, CI and release flow, deployment configuration, Sentry |
| [CONTRIBUTING.md](CONTRIBUTING.md) | team rules, epic branches, pre-commit hook |
| [CLAUDE.md](CLAUDE.md) | the team's rules, for people and AI sessions |
| [api-MedLink](https://github.com/assali-mohamed-ali/api-MedLink) | the API: route contracts (`docs/sprints/sprint-2/plan.md` §4), dev environment |

<p align="center"><sub>MedLink · project of the Labs Cyber Security and Coding module, ESPRIM 5CC1 · 2026–2027</sub></p>

See the [branch and release policy](docs/branch-policy.md) for PR targets and promotions.
