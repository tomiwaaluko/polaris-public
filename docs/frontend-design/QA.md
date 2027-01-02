# Polaris · Verification record

## What was inspected

- Chrome rendered the five primary views at 320, 390, 768, 900, 1100 and 1440 CSS pixels. No horizontal overflow appeared in the checked page containers. [Full-page screenshots](screens) cover all five at 1440 and 390 plus alternate states for four of them. The prototype runs directly from disk.
- Both anonymized reviewers inspected the twelve studies. The art reviewer revisited the cover on desktop and mobile. The engineering reviewer revisited all four operational views. Changes included a clearer dial instruction, larger mobile labels, a more prominent paired outcome, explicit task grades and direct links to the two silent agent reviews.
- Reviewed rendered Figma previews of all ten primary frames and samples of the alternate states. Corrected heading and control wrapping after comparing the first native rendering with Chrome. Verified Newsreader, Inter and IBM Plex Mono across the primary frames, with vertical auto layout at the root of each. The Figma file contains 18 page frames, one mobile navigation frame and a local library. Saved version 2439580857305463591.
- The Figma interaction graph confirms the landing navigation, CTA routes and baseline switch destinations. Figma demonstrates the key comparisons. Use the local browser prototype for arbitrary ticket selection, all dial links, code copying and disclosure behavior. Figma uses fixed breakpoints, explicit text breaks and a separate menu screen. Typography can differ slightly from the WOFF2 browser rendering.

## Automated checks

| Check | Coverage | Result |
|---|---|---|
| JSON equality | Both complete objects compared with source at f6b1afd | Passed |
| Scripted refund episodes | 60 tickets × two scripts × two stores, checked call payloads, paid amounts and task grades | 240 passed |
| Recorded Claude rows | 12 pairs, checked tool names, arguments and request ledgers | 24 passed |
| Dial destinations | Twelve positions in each policy and exactly three paths per diagram | 24 passed |
| Reports | Numerators recalculated by summing saved row scores for both columns in each study | 38 passed |
| Mobile path | Change dial policy, open 08, switch stores, select another pair, open menu, switch script, expand fixture, change report and go back | Passed |
| Network | Requests observed during local interaction test | No HTTP requests |
| Text contrast | Ink, signal, muted and green against paper | 15.19, 5.69, 5.79 and 6.69 to one |
| Wash contrast | Same four foregrounds against receipt background | 13.78, 5.16, 5.26 and 6.07 to one |

This review used Chrome emulation and Figma previews. Physical phones, other browser engines, screen reader sessions and human usability studies remain untested. No experiment was rerun, and no external customer or payment system was contacted. Only the historical evidence was inspected. The Python checkout remained clean.

## Recheck by hand

1. Open [Polaris](prototype/index.html) and select Baseline. Follow station 08. Check TCK-67842, then compare the controlled run. The refused write and subsequent invalid escalation must remain inspectable.
2. In Sandbox, compare the naive and reference scripts. The controlled message changes from a review acknowledgment to a refund receipt for 11176 minor units. The original order is $118.76.
3. In Evidence, compare the two studies. Confirm that the 12-pair study includes two successes without a host rewrite or handoff. Follow wrong owner and above limit. The separate regression table must still show five unnecessary reviews.
4. At phone width open and dismiss the navigation with Escape. Check that focus returns to Menu. Open Architecture and copy the offline verification command. Do not run it as part of the interface.
5. Open [the reference library](references/index.html) for 20 rendered destinations. Captures record the public pages as encountered, including redirects, changing content and any consent overlays. The generation contact sheet used four of those screenshots. The original research captures are in the local design package. The two engines each received six independent prompts. Nano Banana 3 used 4K high thinking and 12 Higgsfield credits in total. The native engine used the built-in image generation tool. No generated screenshot is embedded in the product.

## Source and license boundaries

The [MIT license](prototype/LICENSE) and [notices](prototype/NOTICE) accompany the repository material. Each webfont family includes its own OFL text. The public website captures are for private design review and retain their original ownership. [21st terms](https://21st.dev/terms) and [Aceternity licensing](https://ui.aceternity.com/pricing) were reviewed. No component registry code, third-party screenshots or paid template assets ship inside the prototype.
