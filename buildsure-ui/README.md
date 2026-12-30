# BuildSure UI

The web application for reviewing HVAC submittals against project requirements. It needs [`buildsure-api`](../buildsure-api).

## Run it locally

Needs Node 22.12 or newer. Start the API first (see its README), then:

```sh
npm ci
cp .env.example .env     # optional: the defaults work with the API on port 8000
npm run dev
```

Open <http://localhost:5173> and sign in, for example as `engineer@demo.buildsure.example` with the password
`demo-password-2026`. Use `localhost`, not `127.0.0.1`: the API accepts only the addresses it is told about.

If you add packages with npm 10 and it fails with a peer dependency error, add `--legacy-peer-deps`. `npm ci` works without it.

## Checks

| Command | What it does |
|---|---|
| `npm run typecheck` | TypeScript, strict |
| `npm run lint` | ESLint |
| `npm test` | Unit and component tests (Vitest) |
| `npm run build` | Production build in `dist` |
| `npm run test:e2e` | Browser tests, about 5 minutes. Run `npm run build` first |

Browser tests start the real API on a new temporary database, so they need `buildsure-api` set up next to this folder. They
use installed Chrome; set `PW_CHANNEL=msedge` for Edge. They cover the main workflows, and open every page in light, dark,
tablet and phone form to check for errors, overflow and WCAG 2.1 A/AA problems that axe can detect.

## Structure

```
src/
  app/         router, providers, page shell
  components/  shared: ui, tables, charts, pdf, evidence, navigation
  features/    one folder per screen or workflow
  hooks/ services/ stores/ utils/
  types/       api.d.ts is generated from openapi.json; do not edit it
e2e/           browser tests
```

- All requests go through `src/services/api.ts`. Its types come from the API, so a changed endpoint fails the type check.
- There is no mock mode. When a request fails, the page shows the error.
- Hiding a button is a convenience. The API checks every permission itself.
- The PDF viewer draws evidence from stored page coordinates, so highlights stay correct at any zoom or rotation.

When the API is on another address, set `VITE_API_BASE_URL` before building and list the UI in `BUILDSURE_ALLOWED_ORIGINS`.
