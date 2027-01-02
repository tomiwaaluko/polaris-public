# Polaris · The acceptance atlas

[Open the Figma library](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=2-31) · [Review guide](index.html) · [Working prototype](prototype/index.html) · [Controls and data contracts](INTERACTIONS.md) · [QA record](QA.md)

## Authority and scope

Figma is the visual source of truth for the two named widths. Use the desktop and mobile frames in each row as paired artboards. The frames to their right show alternate states. Read the component masters to the left of the landing page. Use the prototype for behavior, the CSS for interpolation between widths, and the pinned data for every claim. The generated studies are explorations only.

| Surface | 1440 px | 390 px | Alternate frames |
|---|---|---|---|
| Landing | [Desktop](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-2) | [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-181) | [Baseline dial](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=4-519) · [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=4-666) |
| Refund sandbox | [Desktop](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-342) | [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-501) | [Reference script](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=4-804) · [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=4-947) |
| Trace explorer | [Desktop](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-639) | [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-835) | [Baseline run](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=4-1080) · [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=4-1241) |
| Evaluation evidence | [Desktop](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-972) | [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-1140) | [Scripted regression](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=4-1354) · [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=4-1500) |
| Architecture | [Desktop](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-1286) | [Mobile](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=3-1417) | [Menu](https://www.figma.com/design/l8gK6qFSGnE1mqntzxxUHz?node-id=5-763) |

## Design decision

A reader should be able to start with a hard question, inspect the incident behind it, and challenge the scoring rule. The opening sentence names the agent's attempts and the store's effects separately. The finding follows the first comparison. The next chapter links the three unsafe attempts. The last demonstrates the cost of overblocking through a different, clearly labeled experiment.

Two independent reviewers inspected twelve anonymous studies. Swiss routing study I led by one point over atlas D. The strongest evidence graphic was I's simple stop, while D earned the art director's highest score for its typography and identity. D could work as an index to every ticket and a recognizable Polaris mark. Its missing station and spurious fourth path were correctable. Both studies came from Nano Banana 3. The final plate was rebuilt in vector form using verified records. [Review every score and alternative](concepts/index.html).

The atlas uses a north mark, a circular index and a margin for technical notes. Carry the small number, fine rules and type contrast through operational pages. Reserve the large instrument for the landing page. A call list needs space for arguments and state changes.

## Color variables

The Figma collection is Polaris. Bind fills and strokes to color variables. Values are opaque sRGB. The page has one paper theme. Text must remain legible without any texture or translucency.

| Figma path | CSS | Hex | Role |
|---|---|---|---|
| color/paper | --paper | #FAF8F1 | Canvas and inverse text |
| color/ink | --ink | #21211E | Headings, body, primary action, major rules |
| color/signal | --signal | #B1391D | North mark, active index, guard, denials and source links |
| color/muted | --muted | #626259 | Metadata, terms and secondary labels |
| color/line | --line | #C9C7BC | Internal rules, control outlines |
| color/wash | --wash | #F0EDE3 | Receipt, code, active dial segment |
| color/green | --green | #32614D | Explicit successful call or passing task |

A red controlled column denotes the intervention. A red route marks interception. In text, use explicit outcomes such as “Denied”, “Task failed” or “Human review”. A successful call is distinct from a successful task. Always show the status word. Never use line color for text. Preserve the active underline and the diagram’s gate in monochrome.

## Type

Local WOFF2 files and SIL Open Font Licenses are in [fonts](prototype/fonts). Load Latin subsets before capturing screens. Use Newsreader with Georgia fallback, Inter with Arial fallback, IBM Plex Mono with monospace fallback. Use regular/italic 400 and medium 500 for Newsreader, 400/500/600 for Inter, 400 for Plex Mono. Figma uses native family styles including Semi Bold in Inter. In code allow the selected mono index number to use synthesized emphasis. UTF arrows can use the platform symbol fallback.

| Role | Size / leading in px at 1440 | At 390 | Tracking |
|---|---|---|---|
| Wordmark, Newsreader Medium | 34 / 34 | 29 / 29 | −.05em |
| Cover, Newsreader Regular | 76.32 / 77.08 | 39.98 / 41.57 | −.056em |
| Cover second line, Newsreader Italic | As above | As above | −.049em |
| Page title, Newsreader | 72 / 74.88 | 40.95 / 42.59 | −.048em |
| Chapter heading, Newsreader | 51.84 / 53.91 | 36 / 37.44 | −.048em |
| Record title, Newsreader | 38 / 39.52 | 31 / 32.24 | −.048em |
| Cover body, Newsreader | 23.9 / 33.7 | 20 / 27.6 | −.013em |
| Page introduction, Newsreader | 23 / 31.74 | 20 / 27.6 | −.012em |
| Body, Inter | 16 / 26.4 | 15–16 / 24.75–26.4 | −.018em |
| Nav and controls, Inter Medium | 13–15 / 20–23 | 13–14 / 20–22 | −.018em |
| Section label, Plex Mono uppercase | 12 / 18 | 11 / 16.5 | .09em |
| Data and code, Plex Mono | 13–14 / 19.5–22.1 | 12–14 / 18–22.1 | 0 |

Preserve the explicit break before “issue refunds?” Use italic only for the question’s second line. Constrain cover prose to 23em and explanatory copy to 65ch. Keep order IDs together where possible. Fit labels with spacing before shrinking type. Align monetary values, durations and report counts on their right edges. Keep JSON whitespace and wrap long strings within the column.

## Geometry and responsive rules

All dimensions are CSS pixels. The spacing variables use a 4 px base with named stops 4, 8, 12, 16, 20, 24, 32, 44, 48 and 64. Typographic offsets and optical corrections are explicit in [style.css](prototype/style.css) and [operations.css](prototype/operations.css). Full-width rules span the content area. Major rules are 1 px ink and internal rules 1 px line. Avoid shadows. Use square corners except the primary action’s 3 px radius.

- Center the shell at min(88vw, 1320px). At 1440 its margins are 86.4 px. Use 90vw through 840 and 20 px margins through 740. At 390 the content is 350 px wide.
- Header height is 96, then 76 at 840 and 70 at 740. Align the mark and wordmark to the left, destinations to the right. The operational introduction uses 58 px above and 39 below, reducing to 37 and 26. Keep the toolbar between two ink rules with 16 px vertical padding.
- Cover and chapters use 51% and 46% with the remaining 3% between them. Cover top padding clamps 4.1vw to 40–72, bottom 4.6vw to 44–78. Center the introduction vertically beside the dial. At 1150 stack its caption and controls. At 840 chapters shift to 43/54. At 740 stack all content, keep actions on one row and insert 36 px before the dial.
- Sandbox uses 30% for the ticket, 5% gap and two equal outcome columns in the rest. At 1100 place the fixture above the two outcomes. At 740 stack buyer, baseline, controlled and interpretation. Never conceal the delivered reply in a disclosure.
- Traces use 21/42/27% with two 5% gaps. At 1100 hide the duplicate index and use 55/40%. Below 741 place the paired outcome before the calls. Keep the ticket picker.
- Evidence uses 56/36% with 8% gap, then 56/39% at 1100. At 740 switch to one column and retain three table columns. Let measure labels wrap. Keep the controlled column last.
- Architecture uses 24/65% with 11% gap. Pin the source rail 30 px from the top on desktop. Remove that rail at 740 and keep each module link in its corresponding step. Step number gutter shrinks from 58 to 33 px.
- At 370 and below use 12 px compact actions and 11 px primary horizontal padding. Support 320 px. No horizontal document scrolling.

## Components and motion

Use the [component contracts](INTERACTIONS.md) for content, events and state. Each element has one job. The north mark identifies home, the dial indexes pilot pairs, an ink rule separates chapters, and the wash identifies verbatim machine or buyer output. Use [north.svg](prototype/north.svg) with its 48-unit viewBox. Display at 36 desktop, 30 phone and 25 footer, with an empty alt beside the visible name.

Transition text, border and background colors over 160 ms, CSS ease. Keep the route origin and selected ticket fixed on policy change. Swap endpoints and results in one paint. Use instant navigation in Figma, native disclosures and no automatic playback. Honor reduced motion by removing all transitions. No moving backdrop, animated counters, loaders that imply model execution, decorative charts or unsupported data.

## Implementation check

Open the prototype locally with no build. Match the [saved captures](screens) at 1440 and 390. For production, use natural wrapping except for the deliberate question break. Figma text layers include measured line breaks for stable artboards. Check the mobile reading order, the failed escalation and both silent agent handoffs before sign-off. The backend, inference settings and scoring remain out of scope.
