# dashboard/web — SmartFlora dashboard (Next.js)

Live greenhouse dashboard on Firestore, in the White Greenhouse design ([`docs/design/DESIGN.md`](../../docs/design/DESIGN.md)),
Thai and English. **One gateway is one greenhouse and one sensor node is one pot.** For each pot you can set its name,
plant and optimal ranges, see the history of its sensors, and drag pots into order; everything is saved in Firestore.
Access is Google sign-in plus an allowlist, enforced by the Firestore rules. There is no pump/fan control or camera yet.

## Data

Written by the gateway service ([`gateway/README.md`](../../gateway/README.md)), read-only here:
`gateways/{gateway_id}/nodes/{node_id}` fields `latest` and `status`, and the history
`gateways/{gateway_id}/nodes/{node_id}/readings/{id}`.

Written by the dashboard (and the only fields the Firestore rules let it change):
`gateways/{gateway_id}` fields `name` and `layout` (node ids in display order), and
`gateways/{gateway_id}/nodes/{node_id}` field `config` (`name`, `plant`, `ranges` per metric `soil`/`temp`/`hum`/`lux`).
A pot's range overrides its plant's default from the design doc; "use plant default" removes the override.

## Setup

1. **Web app config.** Firebase console → Project settings → Your apps → add a Web app, then copy the config into
   `.env.local` (template: [`.env.example`](.env.example)).
2. **Sign-in.** Firebase console → Authentication → Sign-in method → enable Google.
3. **Allowlist.** Firestore console → create the collection `allowed_users` and one document per person whose
   **document id is their lower-case Google email** (any field, e.g. `name`). Do this before step 4, or nobody gets in.
4. **Rules.** Publish [`cloud/firestore.rules`](../../cloud/firestore.rules) (Firestore → Rules, or
   `firebase deploy --only firestore:rules` from `cloud/`).

## Run

```bash
npm install
npm run dev      # http://localhost:3000
npm test         # unit tests (merging nodes, status levels)
npm run build && npm start
```

Drag and drop uses the browser's native drag events, which do not work on touch screens: the arrow buttons on each pot
card do the same there. The 3D scene shows up to 9 pots per greenhouse.

Not done yet: hosting config, a Content-Security-Policy (basic security headers are set in `next.config.ts`),
pump/fan control and camera, and deleting old readings (history grows; a Firestore TTL policy on `readings` can expire it).
