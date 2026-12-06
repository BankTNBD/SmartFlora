# cloud

Firebase configuration for SmartFlora:

- [`firebase.json`](firebase.json) — Firestore rules, indexes/TTL, Hosting, and local emulators.
- [`firestore.rules`](firestore.rules) — Security rules for allowlisted dashboard users (`allowed_users/{email}`).
- [`firestore.indexes.json`](firestore.indexes.json) — Firestore TTL policies (`expire_at`) for history collections (`readings`, `tank_readings`, `control_history`, `alerts`).

## Deploy Firestore rules & TTL indexes

Run from `cloud/` after `firebase login` and selecting your project (`firebase use <project-id>`):

```bash
firebase deploy --only firestore
```

> History documents written by the gateway carry `expire_at = ts + retention_days` (default `90` days in `[upload]` of `gateway.toml`; set `0` to disable). Firestore deletes expired documents automatically in the background (typically within 24 hours).

## Deploy Dashboard to Firebase Hosting

The Next.js dashboard (`dashboard/web`) is configured with `output: "export"` so it builds as a static site into `dashboard/web/out`:

```bash
cd ../dashboard/web
npm ci
npm run build
cd ../../cloud
firebase deploy --only hosting
```

Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`) and cache rules are applied by Firebase Hosting in `firebase.json`.
