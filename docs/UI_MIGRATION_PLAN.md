# WasteLens UI Migration Plan: Shadcn Admin Template

Goal: replace the hand-written dashboard in `frontend/` with the open-source **Shadcn Admin** template (Vite + React + TypeScript + Tailwind + shadcn/ui), keeping every WasteLens feature and both run modes (local moto demo and real AWS).

> Assumption to verify in Step 1: repo is `satnaing/shadcn-admin`, uses Vite, TanStack Router, TanStack Table, Tailwind, shadcn/ui and pnpm. Template internals change between versions, so read its structure before editing.

## What must survive the migration
| Feature | Source today |
|---|---|
| Local demo mode (`demoMode` in `config.json`, no login) | `App.jsx` |
| Cognito login for real AWS mode | `auth.js` |
| API calls: `/findings`, `/scans/run`, `/demo/seed`, `/findings/{id}/approve`, `/findings/{id}/ignore`, `/activity`, `/digest` | `App.jsx` |
| Dry-run vs live toggle, confirmation dialogs | `App.jsx` |
| `scripts/deploy_frontend.py` builds `frontend/` and uploads `dist/` | `scripts/` |

## Target screens
1. **Findings** (default): 4 summary cards, savings-by-category bar, data table (sort, filter, search), row click opens a side sheet.
2. **Audit log**: table of events.
3. **Sign in**: Cognito form (real mode only).
Everything else in the template (users, tasks, chats, apps, settings, errors pages) is deleted.

## Steps

### Step 0: Safety
- Do not touch `frontend/` yet. Work in a new folder `frontend-next/`.
- Keep the backend servers (`scripts/local_server.py`) unchanged; it already serves the API.
- Done when: `frontend/` still builds.

### Step 1: Get the template and inspect it
1. Clone: `git clone https://github.com/satnaing/shadcn-admin frontend-next` (needs network access; run outside the sandbox). If git is missing, install it with `winget install Git.Git`.
2. Delete `frontend-next/.git` so it becomes part of this project.
3. Read `package.json`, `src/` layout, the router setup, and how auth is done (the template may use a third-party auth service such as Clerk).
4. Write down: package manager, router type, where the sidebar items are defined, where layout lives.
- Done when: you can list the file paths to change in Steps 3 to 6.

### Step 2: Install and run it untouched
1. Install Node package manager the template needs (`npm install -g pnpm` if it uses pnpm).
2. `pnpm install` (run outside the sandbox), then `pnpm dev` on port 5174.
3. Open it and confirm the template renders.
- Done when: the stock template runs.

### Step 3: Strip it down
1. Remove sidebar entries and routes for: users, tasks, apps, chats, help center, settings, error pages, and any auth providers.
2. Keep: layout shell (sidebar, header), theme toggle, data table component, card, sheet, dialog, badge, button, input, select, toast components.
3. Rename branding to WasteLens (title, logo text, `index.html`).
4. Sidebar items: `Findings`, `Audit log`.
- Done when: the app builds and shows only two nav items.

### Step 4: Config, API client, types
1. Copy `frontend/public/config.json` into `frontend-next/public/config.json` (same keys: `apiUrl`, `userPoolId`, `userPoolClientId`, `dryRun`, `demoMode`).
2. Create `src/lib/config.ts`: fetch `/config.json` once and cache it.
3. Create `src/lib/api.ts`: typed functions `getFindings`, `runScan`, `seedDemo`, `act(findingId, "approve"|"ignore", dryRun)`, `getActivity`, `getDigest`. In demo mode send no `Authorization` header; otherwise send the Cognito JWT.
4. Create `src/types.ts`: `Finding { findingId, type, resourceId, region, monthlyCost, riskLevel, explanation, status, details }`, `Scan`, `ActivityEvent`.
5. Add `pnpm add amazon-cognito-identity-js`; copy `auth.js` to `src/lib/auth.ts`.
6. In `vite.config.ts` add `define: { global: "globalThis" }` (Cognito library needs it).
- Done when: a throwaway page logs `getFindings()` output with the local server running.

### Step 5: Auth and state
1. Create an `AuthProvider` context: if `demoMode`, token is preset; otherwise show the sign-in page and store the JWT in memory.
2. Create a `SettingsProvider` holding `dryRun` (initial value from config).
3. Use TanStack Query (or a simple `useEffect` loader) for findings, with a `refresh()` function after every action.
- Done when: demo mode skips login; real mode shows the sign-in form.

### Step 6: Findings page
1. **Header row**: title, last scan time, buttons `View digest`, `Add sample data`, `Run scan` (demo mode only).
2. **Summary cards (4)**: potential monthly savings (+ annualized), open findings (+ high risk count), remediated (+ recovered cost), categories affected.
3. **Savings by category**: one stacked horizontal bar plus a small table; clicking a row sets the type filter.
4. **Data table** using the template's table component. Columns: Resource (ID + details), Type, Region, Risk, Monthly cost, Status, Actions. Features: column sorting (cost, risk), search box, type filter, status filter (default `open`), pagination at 10 rows.
5. **Row click** opens a shadcn `Sheet` with all facts, assessment text, and Ignore / Remediate buttons.
6. **Confirm dialog** (shadcn `AlertDialog`): wording depends on dry-run vs live; live remediate uses the destructive button style.
7. **Toasts** (template's toast component) for scan done, dry-run plan, remediation result with snapshot ID.
- Done when: every action in the old UI works in the new one against the local server.

### Step 7: Audit log page and digest
1. Audit log: simple table (time, event badge, details) from `/activity`.
2. Digest: `Dialog` with subject and monospace body from `/digest`.
- Done when: events appear after approving a finding.

### Step 8: Visual polish (keep it restrained)
- Use the template's default neutral theme, one accent colour, no gradients.
- Risk as a coloured dot plus text (not big pills); numbers right-aligned with tabular numerals.
- Support light and dark via the template's theme toggle.
- Check at 1440px and 768px widths.
- Done when: no horizontal scroll and no layout breaks.

### Step 9: Swap it in
1. Rename `frontend/` to `frontend-old/`, rename `frontend-next/` to `frontend/`.
2. Confirm `scripts/deploy_frontend.py` still works: it runs `npm install` and `npm run build` and expects `dist/`. Update it to use `pnpm` if the template does, and keep writing `config.json` with `demoMode: false`.
3. Update `README.md` (run instructions and stack), `.gitignore` (`frontend/node_modules`, `frontend/dist`) and `.github/workflows/ci.yml` (add frontend `build` and `lint` steps).
- Done when: `pnpm build` produces `dist/` and the deploy script's paths are correct.

### Step 10: Verify end to end
1. Start `python -m scripts.local_server --port 8000` and the frontend dev server.
2. Walk through: load page, run scan, add sample data, filter, sort, open a finding, preview remediation (dry-run), switch to live, remediate one EBS volume (check the snapshot ID in the audit log), ignore one, view digest.
3. Run `pnpm build` and `pnpm lint`.
4. Run the Python checks (`ruff check .`, `pytest`) to confirm nothing else broke.
5. Delete `frontend-old/` only after you approve the new UI.

## Risks
| Risk | Mitigation |
|---|---|
| Template uses third-party auth (e.g. Clerk) | Remove it in Step 3; use our own `AuthProvider` |
| Template version differs from what this plan assumes | Step 1 inspection before any edits |
| Windows sandbox blocks `pnpm install` / vite build (EPERM) | Run those commands outside the sandbox |
| Cognito library fails in the browser (`global` undefined) | `define: { global: "globalThis" }` in Vite config |
| Large time sink on styling | Stick to template defaults; only change content and columns |

## Effort estimate
Steps 1-3: about 1.5 hours. Steps 4-5: about 1.5 hours. Steps 6-7: about 3 hours. Steps 8-10: about 2 hours. Total: roughly one working day.
