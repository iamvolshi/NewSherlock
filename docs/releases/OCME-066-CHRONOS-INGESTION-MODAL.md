# OCME-066 — :00015-agent-terminal-modal
## Giant Ingestion Modal — Human-Paced Agent Terminal + Ambient Gold Reconstruction Workspace

**Status:** Draft — Ready for Builder  
**Type:** UI / Ingestion / Chronos  
**Related:** ERIE poster (evidence-first, grounding), SHERLOCK Find Your Work screenshot (electric blue), OCME-066 discussion thread  
**Owner:** Sherlock / ERIE

---

## 1. OBJECTIVE

Build a full-screen takeover modal (not a new page) that transforms file ingestion from a terminal dashboard into a modern reconstruction workspace.

It must:

- Gate start until user hits "Starts Investigation"
- Show ingestion as a human-paced, theater-like sequence where each step displays what it is + what's its for with minimum readable time
- Use a broad, extremely low-opacity ambient gold diffusion (5-7%) behind the working area — center feels subtly illuminated, information surfaces stay crisp/restrained
- Color-code agents, keep system one color, red only for errors
- Provide left nav (Summary / Watson / File Selection), right metrics, Sherlock chat after, and final export popup

---

## 2. VISUAL TREATMENT — AMBIENT GOLD DIFFUSION (SHERLOCK / CHRONOS)

**Do NOT do:** gold UI, gold panels, gold buttons.

**Do:**

- Base background: deep dark `#0A0E14` / `#0B0F16` (from ERIE poster)
- Ambient layer: huge radial gradient, 200-300% viewport size, centered slightly above center of working area
- Color: Watson bronze `#C49A6C` at 5-7% opacity — very broad diffusion
- Second optional layer: even larger, 2-3% opacity, warm `#E9A35A` to add depth
- Blur: 80-120px
- Effect: center feels subtly illuminated, like light table / reconstruction workspace
- Information surfaces: crisp, restrained, high-contrast, no gold fill, retain immediate readability
- The 5-7% glow provides depth without competing with terminal text

**Reference from ERIE poster value check:**

ERIE poster shows Evidence Items 1,246 / Entities 428 / Claims 312 / Relations 1,982 / Confidence 87% + Evidence Graph + Reasoning Trace + Hypotheses

Value insight: ingestion should surface those same signals — not just file counts, but emerging evidence graph / confidence / relations as it builds. That is the "value" behind the poster.

---

## 3. COLOR SYSTEM — FINAL LOCKED

**Rule:** System = one color. Agents + ERIE = own colors. Red = errors only. No red for processes.

| Token      | Hex       | Usage                                                                 |
|------------|-----------|-----------------------------------------------------------------------|
| SYSTEM     | `#9AA0A6` | All generic processes: EXTRACTOR, LINKER, PARSER, THREADING, INGEST  |
| SHERLOCK   | `#2CE5FF` | Electric blue from Find Your Work screenshot — arrow, underline, active state. Post-ingestion chat |
| WATSON     | `#C49A6C` | Expensive bronze / brushed bronze — expensive gold, old money, NOT yellow `#d9a441` |
| ERIE       | `#6CBF8A` | Grounding green — verification, confidence, evidence-first. From poster 87% bar + graph dots |
| LESTRADE   | `#8A7DCC` | Purple — inspector / assessment                                       |
| WIGGINS    | `#E9A35A` | Warm amber, scrappy, youthful, slightly dirty — NOT cartoon-orange. Separation from ERIE green + Lestrade purple |
| MYCROFT    | `#A8B8C8` | Steel / silver / icy government blue-grey — orchestrate/direct, high-level |
| ERROR      | `#EF4444` | Errors only                                                           |

**Tailwind mapping:**

```
text-sherlock #2CE5FF
text-watson #C49A6C
text-erie #6CBF8A
text-lestrade #8A7DCC
text-wiggins #E9A35A
text-mycroft #A8B8C8
text-system #9AA0A6
```

---

## 4. LAYOUT — GIANT MODAL

Trigger: Find Your Work CTA on landing → opens modal, not new route.

Structure (3-column + center stage):

```
[Left Nav 20%] [Center Terminal 55% + Ambient Gold] [Right Metrics 25%]
```

### Left Nav (inside modal):

Maps to screenshot MISSION CONTROL / POCKET WATCH / CHAMBERS

Items:

- **MISSION CONTROL** → Summary (evidence counts, confidence overall)
- **POCKET WATCH** → Watson screen (reasoning trace)
- **CHAMBERS** → File selection (docs/emails/images/audio/archives)

Active state: underline + Sherlock blue `#2CE5FF`

### Center Terminal:

- Empty state: drop zone, queue
- Ingesting state: human-paced lines appear one at a time
- Final state: Sherlock chat fades in (electric blue)
- Background: ambient gold diffusion 5-7%

### Right Metrics (live):

Inspired by ERIE poster right side

- EVIDENCE ITEMS 1,246 / ENTITIES 428 / CLAIMS 312 / RELATIONS 1,982 / CONFIDENCE 87%
- Live counters: DOCS · EMAIL · IMAGES · AUDIO · ARCHIVES, total size
- TOP CLAIMS BY CONFIDENCE with bars (green/yellow/orange — NOT red)
- EVIDENCE GRAPH mini (dots in agent colors)

---

## 5. HUMAN-PACED SEQUENCE — THEATER

Min display time: 1200ms per step, even if real work took 50ms. Human readable.

### Sequence + Roles (5 steps):

**INGEST → WIGGINS `#E9A35A` — finds / gathers**
Text: "Scouring Export.zip — found 247 emails in hidden threads"
What it is + what's its for

**MODEL → ERIE `#6CBF8A` — structures / grounding**
Text: "Building deterministic semantic model — grounding Spec v3 to licensing call — pulling text to find decisions"

**REASON → WATSON `#C49A6C` — connects**
Text: "Threading licensing call → Spec v3 — what it's for, connecting evidence"

**ASSESS → LESTRADE `#8A7DCC` — evaluates**
Text: "Evaluating confidence — 87% — checking alibis, assessing claims"

**CONCLUDE → MYCROFT `#A8B8C8` — synthesizes / directs**
Text: "Orchestrating whole board — dependencies mapped — directing attention to licensing chain"

### After step 5:

- Terminal dims slightly
- Sherlock chat appears in `#2CE5FF`
- Example: `SHERLOCK: Found it — you want that thing from March? The licensing call?`

### Gating:

- Drop files → no auto-start
- Show queue + "Starts Investigation" button
- Click → ingestion terminal begins

---

## 6. POPUP — REPORT READY

At end of sequence, after Sherlock chat is available:

- Center popup (not red)
- Title: "Report ready to be exported"
- CTA: "CASE GPT Export" (from header spec)
- Style: crisp surface, restrained, sits above ambient gold
- Actions: Export / View in Chambers

---

## 7. STATES

**Empty:** Drop zone, Find Your Work still visible behind modal backdrop, metrics at 0.

**Ingesting:** Center terminal lines appear one by one, left nav disabled or shows progress, right metrics counting up live.

**Complete:** All 5 steps done, Sherlock chat active, left nav enabled, right metrics final, popup shown.

**Error:** Red `#EF4444` only here — "ERIE failed to ground Claim C-210 — missing evidence" — do NOT use red for normal processes.

---

## 8. IMPLEMENTATION NOTES

- **Ambient gold:** `radial-gradient(ellipse at 50% 45%, rgba(196,154,108,0.07) 0%, rgba(233,163,90,0.03) 30%, transparent 70%) + filter: blur(60px)` on wrapper behind center
- **Terminal font:** mono, JetBrains Mono / IBM Plex Mono, 13-14px, line-height 1.6
- **Color for agent label:** use token color, message text in `#ECE6DC` / off-white for readability
- **Min display logic:** `await Promise.all([realWork, delay(1200)])` per step — theater pacing
- **Do NOT animate gold** — static diffusion, subtle
- **Keep info surfaces crisp:** no gold text shadows, no gold borders

---

## 9. ACCEPTANCE CRITERIA

1. Giant modal, not new page, triggered from Find Your Work
2. No auto-start until "Starts Investigation"
3. 5 steps appear one at a time, min 1.2s each, with what it is + what's its for
4. Colors: Wiggins `#E9A35A`, ERIE `#6CBF8A`, Watson `#C49A6C`, Lestrade `#8A7DCC`, Mycroft `#A8B8C8`, Sherlock `#2CE5FF`, System `#9AA0A6`, Error red only
5. Ambient gold diffusion 5-7% behind working area, center subtly illuminated, surfaces crisp
6. Left nav Summary/Watson/File Selection maps to Mission Control/Pocket Watch/Chambers
7. Right metrics live: docs/email/images/audio/archives + evidence items/entities/claims/relations/confidence
8. Sherlock electric blue chat appears after Mycroft directs
9. Final popup "Report ready to be exported" + CASE GPT Export
10. Red never used for processes

---

## 10. VALUE CHECK FROM ERIE POSTER

Poster was informational — extracted value for OCME:

- **Evidence-first reasoning** → ERIE green grounding
- **Explainable AI** → Reasoning Trace visible in Watson screen
- **Structured investigations** → MODEL step
- **Deterministic semantic models** → ERIE structures
- **Probabilistic judgment** → LESTRADE confidence %
- **Transparency & traceability** → terminal shows every step
- **Bottom flow:** INGEST → MODEL → REASON → ASSESS → CONCLUDE maps directly to Wiggins → ERIE → Watson → Lestrade → Mycroft

---

**Ready for `:00015-agent-terminal-modal` builder.**