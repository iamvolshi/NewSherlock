# OCME-066 — Sherlock / CHRONOS Ingestion Modal + Ambient Gold Treatment
*Archimata thread handoff — phone-friendly single file / single-session implementation*

Status: APPROVED — builder-ready spec.
Next revision after this one ships to production.

---

## 1. Objective

Add the **giant modal ingestion flow** that transforms the Find Your Work landing into a full reconstruction workspace — **without a new page navigation**.

Trigger: "Start Investigation" button from the drop-zone hero.
Result: full-screen modal takeover, ambient gold diffusion, color-coded agent terminal, Sherlock chat appearing at the end.

This is OCME-066 / `:00015-agent-terminal-modal`.

---

## 2. Visual direction — ambient gold, not gold UI

**Approved by designer.**

| Property        | Value                      |
|-----------------|----------------------------|
| Background      | `--ground` = `#0a0a0d` (existing `body` background; modal overlay uses same) |
| Ambient layer   | radial gold diffusion, **5–7% opacity**, spread ≥200% viewport, centered slightly above middle |
| Ambient color   | WATSON bronze `#C49A6C` @ 5–7% opacity — **NOT** solid gold `--amber` |
| Info surfaces   | crisp, restrained, high-contrast, **no gold fills** |
| Result          | center feels subtly illuminated like a modern reconstruction workspace |

> "Not 'gold UI,' but a very broad, extremely low-opacity ambient gold diffusion behind the working area so the center feels subtly illuminated."

---

## 3. Locked agent color system

| Entity   | Hex       | Role / Vibe                              |
|----------|-----------|------------------------------------------|
| SYSTEM   | `#9AA0A6` | Neutral grey — INGEST/MODEL/LINK/EXTRACT/PARSING share one color |
| SHERLOCK | `#2CE5FF` | Electric blue — chat agent after ingestion |
| WATSON   | `#C49A6C` | Expensive brushed bronze — connects threads |
| ERIE     | `#6CBF8A` | Grounding green — structures/grounds     |
| LESTRADE | `#8A7DCC` | Purple — evaluates/assesses confidence   |
| WIGGINS  | `#E9A35A` | Warm amber — scamp/gatherer, youthful    |
| MYCROFT  | `#A8B8C8` | Steel/silver — orchestrates/directions   |
| ERROR    | `#EF4444` | **Errors only**                           |

> Designer notes: "Sherlock is blue, electric blue kinda — from screenshot." "Watson GOLDish, more bronze, expensive looking." "Red is for errors only."

---

## 4. Modal flow — single-step, full-screen takeover

Triggered from the hero "Start Investigation" button (`#startInvestigationBtn`).

### Layout (3-panel):
```
┌─────────────────────────────────────────────────────────────┐
│  Ambient gold diffusion (5-7% #C49A6C radial, huge spread)  │
├─────────────┬──────────────────────────────┬───────────────┤
│ Left nav    │ Center terminal              │ Right metrics │
│             │                              │               │
│ • Summary   │ 00:01 [SYSTEM #9AA0A6] …      │ DOCUMENTS 12  │
│ • Watson    │ 00:02 [WIGGINS #E9A35A] …    │ EMAIL 247     │
│ • Files     │ 00:03 [ERIE #6CBF8A] …       │ IMAGES 23     │
│             │ 00:04 [WATSON #C49A6C] …     │ AUDIO 5      │
│             │ 00:05 [LESTRADE #8A7DCC] …   │ ARCHIVES 1    │
│             │ 00:06 [MYCROFT #A8B8C8] …   │ TOTAL 290    │
│             │ 1,246 evidence items          │              │
│             │                               │              │
│             │ [SHERLOCK #2CE5FF] Found it — │              │
│             │ chat faded in                │              │
└─────────────┴──────────────────────────────┴───────────────┘
```

**Center**: step-by-step terminal, human-paced, **MIN 1.2s per step** even if real processing is 50ms.

### Sequence (FINAL):

1. **INGEST** → `WIGGINS #E9A35A` — finds/gathers
   - `00:01 [SYSTEM #9AA0A6] Extracting files from Export.zip...`
   - `00:02 [WIGGINS #E9A35A] Found 247 emails, 12 docs in hidden threads`
2. **MODEL** → `ERIE #6CBF8A` — structures/grounds
   - `00:03 [ERIE #6CBF8A] Grounding Claim C-210 to Evidence E-1024`
3. **REASON** → `WATSON #C49A6C` — connects
   - `00:04 [WATSON #C49A6C] Reasoning: licensing call connects Spec v3 decision`
4. **ASSESS** → `LESTRADE #8A7DCC` — evaluates
   - `00:05 [LESTRADE #8A7DCC] Assessing confidence — 87%`
5. **CONCLUDE** → `MYCROFT #A8B8C8` — orchestrates
   - `00:06 [MYCROFT #A8B8C8] Orchestrating — directing next attention to licensing chain`
6. **SHERLOCK appears**
   - `00:07 [SHERLOCK #2CE5FF] Found it — you want the licensing call from March?`

---

## 5. UI component specs

### 5.1 Start Investigation
Add `#startInvestigationBtn` to `src/assets/app.js` HERO template — replaces drop-zone primary CTA when clicked.

```html
<button id="startInvestigationBtn" class="btn btn--primary">Start Investigation</button>
```

### 5.2 Modal container
New `#investigationModal` appended to `document.body`.

Classes:
- `.investigation-modal` — fixed inset-0, z-index 9000, background `rgba(10,14,20,0.98)`
- `.investigation-modal__ambient` — absolute inset-0, radial-gradient of `rgba(196,154,108,0.06)` at 220% size, animation `pulse-glow 12s ease-in-out infinite` (very subtle)
- `.investigation-modal__content` — relative container, max-width 1200px, mx-auto, p-4

### 5.3 Terminal center
- `.investigation-terminal` — monospace font (`'JetBrains Mono', monospace`), `white-space: pre-wrap`
- `.terminal-line` — colored by class: `.agent--system`, `.agent--sherlock`, `.agent--wiggins`, `.agent--erie`, `.agent--watson`, `.agent--lestrade`, `.agent--mycroft`
- Timestamp `00:01` in `#6AA1B8`
- Agent label in respective agent color
- Message body in `#ece6dc` (off-white for readability)

### 5.4 Right metrics
- `.investigation-metrics` — small cards with counts
- `.metric-item` — label (grey `#9AA0A6`) + value (`#ece6dc`)
- "1,246 evidence items" footer in `#6CBF8A`

### 5.5 Sherlock chat at end
- `.sherlock-chat` — fades in (opacity 0 → 1, 600ms ease)
- Prompt-style output: `Found it — you want the licensing call from March?`
- Input field: `<input placeholder="Ask SHERLOCK anything…" class="sherlock-input">`

### 5.6 Left nav
- `.investigation-nav` — vertical tabs: Summary / Watson screen / File selection
- Active state: `#2CE5FF` underline
- These map to the MISSION CONTROL / POCKET WATCH / CHAMBERS screenshot references

---

## 6. Animation timing

- **Step duration**: 1200ms minimum per line (even if backend resolves faster — human-read pace)
- **Line stagger**: 400ms between lines
- **Sherlock fade-in**: 600ms after last step
- **Ambient glow pulse**: 12000ms loop, 5% opacity delta (subtle)

---

## 7. Backend considerations

Chronos already has:
- `/api/cases` — create case
- `/api/cases/{id}/evidence` — upload evidence
- `/api/access-request` — form submission

New (optional, stubbed in this PR):
- `/api/investigations` — POST creates investigation + kicks off async pipeline
- Pipeline emits progress via SSE or polling — **NOT required for v1**; we simulate the steps client-side for the demo.

---

## 8. Styling tokens (must NOT change)

| Token        | CSS Variable        | Value       | Used By                          |
|--------------|---------------------|-------------|----------------------------------|
| Topbar bg    | `--surface`         | `#0e0e12`   | `.topbar`                        |
| Body bg      | `--ground`          | `#0a0a0d`   | page + modal overlay             |
| Amber        | `--amber`           | `#d9a441`   | buttons, "Open workspace →"      |
| Off-white    | `--text`            | `#ece6dc`   | body text, terminal message      |
| System grey  | `#9AA0A6`   | SYSTEM agent                     |
| Electric blue| `#2CE5FF`   | SHERLOCK agent                   |
| Bronze       | `#C49A6C`   | WATSON agent + ambient diffusion |
| Green        | `#6CBF8A`   | ERIE agent                       |
| Purple       | `#8A7DCC`   | LESTRADE agent                   |
| Amber        | `#E9A35A`   | WIGGINS agent                    |
| Silver       | `#A8B8C8`   | MYCROFT agent                    |
| Error red    | `#EF4444`   | errors only                      |

Fonts:
- Headers: `Newsreader` (serif)
- Body: `Inter` (sans-serif)
- Terminal/code: `JetBrains Mono` (monospace)

---

## 9. Implementation checklist

- [ ] Add `#startInvestigationBtn` to HERO template
- [ ] Add `.investigation-modal` HTML/CSS (hidden by default)
- [ ] Wire click → `openInvestigationModal()`
- [ ] Center panel: terminal lines with color-coded spans
- [ ] Left nav: Summary / Watson / Files tabs
- [ ] Right panel: metrics live-update
- [ ] 1.2s-per-step timing simulation for demo
- [ ] Ambient gold radial diffusion in CSS
- [ ] Sherlock chat fade-in at step 7
- [ ] `node --check` on `app.js`
- [ ] Deploy via `firebase deploy --only hosting`

---

*Handoff doc generated for OCME-066 — :00015-agent-terminal-modal.*