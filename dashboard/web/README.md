# dashboard/web — SmartFlora dashboard (Next.js)

Live greenhouse dashboard on Firestore, in the White Greenhouse design ([`docs/design/DESIGN.md`](../../docs/design/DESIGN.md)),
Thai and English. **One gateway is one greenhouse and one sensor node is one pot.** For each pot you can set its name,
plant and optimal ranges, see the history of its sensors, and drag pots into order; everything is saved in Firestore.
Access is Google sign-in plus an allowlist, enforced by the Firestore rules. Each greenhouse also shows its water tank (level and TDS, from sensors wired to the gateway) and
switches its water pump and fan, by hand or in the gateway's auto mode (see [`gateway/README.md`](../../gateway/README.md)).
It shows since when the pump and fan have been on or off, a timeline of when they ran, and the history of the
gateway's alerts (the same ones its Discord bot posts). Point at or touch a history chart to read a sample.

## Data

Written by the gateway service ([`gateway/README.md`](../../gateway/README.md)), read-only here:
`gateways/{gateway_id}/nodes/{node_id}` fields `latest` and `status`, and the history
`gateways/{gateway_id}/nodes/{node_id}/readings/{id}`; on the gateway document `tank` and `control`, with the history
`gateways/{gateway_id}/tank_readings/{id}`, `.../control_history/{id}` and `.../alerts/{id}`.

Written by the dashboard (and the only fields the Firestore rules let it change):
`gateways/{gateway_id}` fields `name`, `layout` (node ids in display order) and `positions` (node id to `[x, z]` on the
greenhouse floor, set by dragging pots in the 3D scene's "Arrange pots" mode; no entry = automatic grid) and
`control_config.mode` (`auto` / `manual`); new documents in `gateways/{gateway_id}/commands` to switch the pump or fan
(the switches move only when the gateway reports the relay changed); and
`gateways/{gateway_id}/nodes/{node_id}` field `config` (`name`, `plant`, `ranges` per metric `soil`/`temp`/`hum`/`lux`).
A pot's range overrides its plant type's range; "use plant default" removes the override.

Plant types (name in Thai/English, 3D model shape and colours, optimal ranges) are edited on the `/plants` page and
stored as `plant_types/{id}`. The four built-in types (design doc §4.1) work without any document; saving one changes it,
and "Restore defaults" deletes the document again.

## UI

Tailwind CSS v4 and [shadcn/ui](https://ui.shadcn.com) (Radix, components in `components/ui`, config in
`components.json`). The White Greenhouse tokens from the design doc are the shadcn theme variables in
`app/globals.css` (`--primary` is the green, `--warning` and `--destructive` the status colours); change the look there,
not in components. Add components with `npx shadcn@latest add <name>`.

## Setup

1. **Web app config.** Firebase console → Project settings → Your apps → add a Web app, then copy the config into
   `.env.local` (template: [`.env.example`](.env.example)).
2. **Sign-in.** Firebase console → Authentication → Sign-in method → enable Google.
3. **Allowlist.** Firestore console → create the collection `allowed_users` and one document per person whose
   **document id is their lower-case Google email** (any field, e.g. `name`). Do this before step 4, or nobody gets in.
4. **Rules.** Publish [`cloud/firestore.rules`](../../cloud/firestore.rules) (Firestore → Rules, or
   `firebase deploy --only firestore:rules` from `cloud/`). Publish them again after an update that changes them, or the new
   parts of the page report that they cannot be read.

## Run

```bash
npm install
npm run dev      # http://localhost:3000
npm test         # unit tests (merging nodes, status levels)
npm run build && npm start
```

## Try it without the real project (Firebase emulator)

Start the emulators (`cd cloud && npx firebase-tools emulators:start --only firestore,auth --project demo-smartflora`),
then run the app with `NEXT_PUBLIC_FIREBASE_EMULATOR_HOST=127.0.0.1` and fake `NEXT_PUBLIC_FIREBASE_*` values (see
[`.env.example`](.env.example)). "Sign in with Google" then signs in as `tester@example.com` without a popup, so that
address needs a document in `allowed_users`. To see the tank and switches working, also run the gateway against the
emulator with simulated hardware (see [`gateway/README.md`](../../gateway/README.md)).

Drag and drop uses the browser's native drag events, which do not work on touch screens: the arrow buttons on each pot
card do the same there. The 3D scene shows up to 9 pots per greenhouse.

## Production

The app is a static export (`npm run build` writes `out/`). Hosting, the security headers and the Firestore TTL policies
are in [`cloud/`](../../cloud/README.md), with the deploy commands. Not done yet: a Content-Security-Policy.
