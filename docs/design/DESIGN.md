# SmartFlora Design System

Design system for the smart-greenhouse web dashboard — the **White Greenhouse** theme, available in Thai and English.
This document is the specification for building new pages and components so that their look and behavior stay consistent.

## 1. Principles

1. **Clean and bright, like a glass greenhouse** — white and light-gray surfaces, with green as the only primary color.
2. **Data first** — large, readable numbers, always accompanied by units and the optimal range.
3. **Status is conveyed by color + text** — never by color alone.
4. **Thai-first** — fonts and line spacing are tuned for comfortable Thai reading; English is the alternative.
5. **Be explicit when data is simulated** — whenever data is not real, show the DEMO badge and banner.

## 2. Design tokens

Defined as CSS custom properties on `:root`. Do not hard-code colors in components (exceptions: the 3D scene §8 and the DEMO banner §5.8).

```css
:root{
  /* Color */
  --bg:#f6f8f8;
  --surface:rgba(255,255,255,.92);
  --text:#1f2a2e;
  --muted:#6b7a80;
  --accent:#3f8a5a;     /* primary / normal status */
  --accent-2:#d49f3e;   /* warning */
  --danger:#c46849;     /* severe abnormality */
  --border:#dfe6e8;
  --bgimg:linear-gradient(180deg,#e8f1f6 0,#f6f8f8 420px);

  /* Shape */
  --radius:18px;
  --shadow:0 8px 24px rgba(120,70,40,.14);

  /* Typography */
  --font:'Noto Sans Thai','Avenir Next','Segoe UI',system-ui,sans-serif;
  --head:var(--font);
}
```

Font loading: `https://fonts.googleapis.com/css2?family=Noto+Sans+Thai:wght@400;600;700&display=swap`

### 2.1 Color meanings

| Token | Used for |
|---|---|
| `--bg` | Page background; text color on selected buttons |
| `--surface` | Cards, chips, inputs, labels over the 3D scene |
| `--text` | Primary text |
| `--muted` | Secondary text, labels, descriptions |
| `--accent` | Buttons, link hover, normal status, chart lines |
| `--accent-2` | Warnings, DEMO badge, greenhouse selection frame in the 3D scene, focus ring |
| `--danger` | Severe abnormality |
| `--border` | All borders |

Status classes: `.ok` = `--accent`, `.warn` = `--accent-2`, `.bad` = `--danger`

### 2.2 Typography

Use weights 400 / 600 / 700. Body `line-height` is `1.5` (never below 1.4, or Thai vowels and tone marks collide).

| Role | Size | Weight |
|---|---|---|
| Hero `h1` | `clamp(2rem, 6vw, 3.2rem)`, line-height 1.1 | 700 |
| Section heading `h2` | `1.4rem` | 700 |
| Large number in a card | `2rem` | 700 |
| Number unit | `.9rem`, color `--muted` | 400 |
| Body text | `1rem` | 400 |
| Hero description | `1.05rem`, `--muted`, max width `60ch` | 400 |
| Chip | `.85rem` | 400 |
| Card label | `.8rem`, `--muted` | 400 |
| Status pill / hint / optimal range | `.75rem`–`.8rem` | 400 |
| Event log | `.8rem` monospace | 400 |

Thai text: **never** apply `text-transform: uppercase` or `letter-spacing` to translatable text.

### 2.3 Spacing, radius, shadow

- **Base radius** `--radius` (18px) — all others derive from it:
  - Cards, 3D stage: `1×`
  - Buttons, chips: `.7×` (≈12.6px)
  - Camera image: `.6×`
  - Inputs, selects, alerts: `.5×` (9px)
  - Status pill, DEMO badge: `99px`
- **Shadow** `--shadow` is used on cards and the 3D stage only.
- **Spacing:** grid gap 14px · card padding 16px · gap between sections 36px · page side margin 16px
- **Content width:** max 1080px, centered.

## 3. Page layout

```
Header (sticky)  : logo + DEMO badge | anchor menu | language switch
Banner           : DEMO banner
Hero             : heading + description
Overview         : 4 KPI cards + alerts card
3D scene         : stage
Details          : greenhouse tabs + name/plant/status + 4 metric tiles + CSV export
Controls         : control card | camera | event log
Footer           : group name + version text
```

- Grid: `repeat(auto-fit, minmax(210px, 1fr))` for KPIs/tiles · `minmax(260px, 1fr)` for control cards
- **Mobile-first:** no horizontal scroll; hide the anchor menu at widths ≤ 640px
- Set `scroll-behavior: smooth` and `scroll-padding-top: 70px` to offset the header
- Header: same background as the page + bottom border `--border`, `position: sticky`, `z-index: 5`

## 4. Data model

Each **greenhouse** has its own: name, plant species, 4 sensor values, water pump, fan, and mode (auto/manual).

- Starts with 3 greenhouses; up to 6 can be added; can be removed down to 1
- Default name "Greenhouse {A–F}" (Thai: "โรงเรือน {A–F}"); user-editable, max 24 characters
- A greenhouse is selected from the tabs or by clicking in the 3D scene — both must stay in sync

### 4.1 Metrics and optimal ranges

| Plant | Soil moisture % | Temperature °C | Air humidity % | Light lx |
|---|---|---|---|---|
| Tomato | 55–75 | 20–30 | 55–75 | 15,000–40,000 |
| Basil | 50–70 | 18–28 | 40–65 | 10,000–30,000 |
| Lettuce | 60–80 | 15–22 | 50–70 | 8,000–20,000 |
| Chili pepper | 45–65 | 22–32 | 50–70 | 15,000–40,000 |

Level: below range = `low` · above range = `high` · within range = `ok`
Greenhouse health: 0 abnormal values = normal (green) · 1 value = yellow · 2 or more = red

### 4.2 Control modes

- **Auto (default):** pump turns on when soil moisture < lower bound + 5 · fan turns on when temperature > upper bound − 1 or air humidity > upper bound − 3 · pump/fan buttons are disabled. An AI model may move these points for a limited time ([`gateway/README.md`](../../gateway/README.md#ai-advice-gemini))
- **Manual:** the user toggles the pump/fan directly
- **Emergency stop** (a button on a sensor node) and **float switch:** in both modes the stop keeps pump and fan off until it is released, the float switch keeps the pump off; the controls say why ([`gateway/README.md`](../../gateway/README.md#tank-pump-and-fan))

### 4.3 Alerts
Shows the out-of-range values of **all greenhouses** live. An entry disappears on its own once the value returns to range.

Below it, the **alert history** lists what the gateways recorded: when each problem started and ended. The gateway posts the same events to a Discord channel (see [`gateway/README.md`](../../gateway/README.md)).

### 4.4 Browser storage
Store only **settings** (language, selected greenhouse, names/plants/modes) in `localStorage`, and wrap every read/write in try/catch (it may be unavailable in private mode or some environments). Sensor values are not stored.

## 5. Components

### 5.1 Card
Background `--surface` · 1px border `--border` · radius `--radius` · padding 16px · `--shadow`
Hover: lift with `translateY(-2px)` over 150ms — only when the user has not set `prefers-reduced-motion: reduce`

### 5.2 Metric tile
A card containing:
- Label (small, `--muted`)
- Large number + small unit
- Status pill + text "Optimal range x–y unit"
- Sparkline (canvas 44px tall, 100% wide): `--accent` line 2px thick, last 40 points, scaled to the min–max of those 40 points

### 5.3 Chip
Toggle selection button (language, time of day, greenhouse tabs)
- Default: background `--surface`, border `--border`
- Selected (`aria-pressed="true"`): background `--accent`, text color `--bg`
- Greenhouse tabs have an 8px leading **status dot**: green = normal · yellow = 1 abnormal value · red = more than 1

### 5.4 Button
Outline in `--accent` with transparent background · on state (`aria-pressed="true"`): background `--accent`
Disabled: `opacity .4` + `cursor: not-allowed`, used when: auto mode locks the pump/fan · 6 greenhouses reached (add button) · 1 greenhouse left (remove button)

### 5.5 Form controls
`select` and `input`: background `--surface` · border `--border` · radius `.5×` · padding 8px · name input width `11rem`

### 5.6 Status pill
Text `.75rem` · border `--border` · pill radius · text color from the `.ok/.warn/.bad` class
Text: "In range / Low / High" (Thai: "อยู่ในช่วง / ต่ำ / สูง")

### 5.7 Alert
Message bar, padding 8×12, with a 4px left border:
- Green = normal ("All normal, no alerts")
- Yellow = too low
- Red = too high

Format: **Greenhouse name** · metric + level (current value, optimal range x–y) — wrap the list in `aria-live="polite"`

### 5.8 DEMO badge and banner
- **Badge:** background `--accent-2` · white text `.65rem` bold · `letter-spacing .08em` · pill shape · placed after the logo
- **Banner:** background `#fff6e0` · text `#7a5a12` · bottom border `#f0dfb0` · centered `.82rem`
- Always use both together when data is simulated; remove only once real sensors are connected (the banner colors are a non-token exception)

### 5.9 Actuator dot
10px circle: gray `--muted` = off · `--accent` + `0 0 8px` glow = on (used for the water pump and fan)

### 5.10 Event log
Monospace `.8rem` in `--muted` · max height 140px, scrollable · keeps the latest 30 entries (newest on top) · time shown by locale (`th-TH` / `en-GB`)

### 5.11 Camera image (placeholder)
16:9 ratio · dark-to-light green gradient (`#2c5a2f → #7fb069 → #2c5a2f`) · a label at the bottom left saying the image is simulated (text translated per language)

### 5.12 3D stage
Height `min(62vh, 520px)` · radius `--radius` · border `--border` · `--shadow` · `touch-action: none`
Overlaid on the scene: top left = time-of-day chips · bottom left = caption (name · plant · soil moisture · status · watering / fan on) · bottom right = usage hint

## 6. Language (i18n)

- Default is **Thai**; switch Thai/EN instantly without reloading the page
- Keep all text in a bilingual dictionary with identical keys — adding new text means filling in both languages
- Use English keys as the internal plant identifiers (`Tomato`, `Basil`, `Lettuce`, `Chili pepper`) and translate at render time
- Store event-log entries as **key + parameters** and translate when drawing, so switching language also updates the history
- Format numbers and times with `toLocaleString` / `toLocaleTimeString` for the active locale
- Set `<html lang>` to match the selected language
- Thai text is usually longer than English — do not fix the width of buttons, badges, or labels
- CSV export must start with a BOM (`U+FEFF`) and use UTF-8 so Excel reads Thai correctly

### Core strings (Thai / English)

| Topic | Thai | English |
|---|---|---|
| Overview | ภาพรวมฟาร์ม | Farm overview |
| Alerts | การแจ้งเตือน | Alerts |
| Greenhouse | โรงเรือน | Greenhouse |
| Soil moisture | ความชื้นดิน | Soil moisture |
| Temperature | อุณหภูมิอากาศ | Air temperature |
| Air humidity | ความชื้นอากาศ | Air humidity |
| Light | ความเข้มแสง | Light intensity |
| Pump | ปั๊มน้ำ | Water pump |
| Fan | พัดลมระบายอากาศ | Ventilation fan |
| Mode | อัตโนมัติ / ด้วยตนเอง | Auto / Manual |
| On / Off | เปิด / ปิด | On / Off |
| Time of day | เช้า / ยามเย็น / พลบค่ำ | Morning / Golden hour / Dusk |

## 7. Accessibility

- Every status has **text** alongside color
- Toggle buttons use `aria-pressed` · button groups have `aria-label` · the alert list uses `aria-live="polite"`
- Focus ring: `outline: 2px solid var(--accent-2); outline-offset: 2px` on chips, buttons, and selects
- Contrast of primary text `--text` on `--bg` exceeds AA; `--muted` is for secondary text that is not essential information only
- Respect `prefers-reduced-motion`
- The 3D scene is supplementary: everything shown in the scene must also be available as text in the dashboard

## 8. 3D scene (Three.js r170)

### 8.1 One greenhouse (scene units)

| Part | Details |
|---|---|
| Size | 5.6 wide × 5.6 deep, walls 2.2 high, gable roof 3.4 high |
| Floor | White concrete slab `#fafafa` + checkerboard tiles `#e6e8e6` |
| Frame | White posts/beams `#ffffff` with slight emission (emissive 0.35) so they don't look cream under warm light |
| Glass | `#dff1ff` 16% transparent, no depth write; all 4 walls + 2 roof sides + gable ends |
| Door | White frame on the front wall |
| Pots | Terracotta `#c46849`, 4 pots (offset ±0.8), soil `#3d2719`, planted with the single species chosen for the greenhouse |
| Name label | Sprite above the roof "greenhouse name · plant name", white background, text `#1f2a2e` |
| Selection frame | Rectangle in `--accent-2` around the floor of the selected greenhouse |

### 8.2 Plants (built in code, no prebuilt models)

| Plant | Shape | Color |
|---|---|---|
| Tomato | Tall stem, layered leaves + 5 round fruits | Leaves `#4f8f3a`, fruit `#d8432f` |
| Basil | 3 stacked layers of round leaves | `#3f8f3a` |
| Lettuce | 3 stacked layers of spread leaves | `#8bc34a` → `#aed86b` |
| Chili pepper | Tall stem, slender leaves + 5 hanging pods | Leaves `#3f8a36`, pods `#d62f1f` |

### 8.3 Data bound to visuals

- **Plant size** follows that greenhouse's soil moisture (scale 0.6–1.1, smoothed)
- **Yellow leaves** `#c9b037` increase with the number of abnormal values (30% per value, max 100%)
- **Pump on:** water drops `#6ec1ff` fall inside that greenhouse
- **Fan on:** plants sway faster
- **Sunlight brightness** follows the selected greenhouse's light value (multiplier 0.75–1.25, except at dusk)

### 8.4 Lighting by time of day

| Time | Background | Sunlight | Notes |
|---|---|---|---|
| Morning | `#eaf2f8` | `#fffcf0` × 1.45 | Bright sky |
| Golden hour (default) | `#eef2f2` | `#fff2db` × 1.55 | Warm |
| Dusk | `#1c1e28` | `#9bb8e5` × 0.5 | Orange lamps `#ffa347` on in every greenhouse |

Lights: Hemisphere + Ambient + Directional (shadows) + fill Directional; PCF Soft shadows at 2048×2048; shadow-catching floor at 18% opacity.

### 8.5 Interaction and performance

- Drag = rotate · mouse wheel / pinch = zoom (distance 3.5–60) · camera angle is clamped so it can't go below the floor
- Click a greenhouse = select (a drag over 5px does not count as a click)
- Grid layout, max 3 greenhouses per row, 7.2 units apart; re-frame the camera when the greenhouse count changes
- Stop rendering when the tab is hidden
- Cap pixel ratio at 2
- When rebuilding the scene, dispose the old greenhouse's own geometry/textures/materials

## 9. Do / Don't

**Do**
- Always use the color and radius tokens; any new status color must come with text
- Show the unit and optimal range whenever a sensor value is displayed
- Add new text in both languages
- Show the DEMO badge and banner whenever data is simulated

**Don't**
- Use any green other than `--accent` as a UI color (greens in the 3D scene are plant colors, not UI colors)
- Use uppercase or letter-spacing on Thai text
- Fix the width of translatable text
- Show simulated values as if they were real without a label

## 10. Limitations and next steps

- Internet is required for the Thai font (Google Fonts) and Three.js (CDN) — self-host the files to use it offline
- `--shadow` is a warm brown tint; consider changing it to a cool gray to suit the white theme better
- The UI has no dark mode yet (at "Dusk" only the 3D scene changes) — if added, define the same token set under `@media (prefers-color-scheme: dark)`
