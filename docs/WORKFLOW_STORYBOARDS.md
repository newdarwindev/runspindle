# Composition workflow storyboards

The [editable scenario manifest](../visual/storyboards.json) follows a shared
synthetic task, host, native session, artifact, trace and clock across these
references. The [contact sheet](../visual/reference/contact-sheet.png) shows the
complete sequence. Use the [standalone HTML](../visual/reference/index.html)
locally for the responsive layout and keyboard navigation.

| Scenario | Reference | Review focus |
| --- | --- | --- |
| [H01](https://github.com/newdarwindev/runspindle/issues/8) | [Progress](../visual/reference/h01.png) | Duplicate intake, native identity and interrupted progress |
| [H06](https://github.com/newdarwindev/runspindle/issues/13) | [Takeover](../visual/reference/h06.png) | Passive viewing, denied takeover and interrupted handback |
| [H07](https://github.com/newdarwindev/runspindle/issues/14) | [Artifact receipt](../visual/reference/h07.png) | Exact acceptance, uncertain delivery and independent readback |
| [H09](https://github.com/newdarwindev/runspindle/issues/16) | [Fleet](../visual/reference/h09.png) | Fresh, stale and disconnected observations |
| [H08](https://github.com/newdarwindev/runspindle/issues/15) | [Telemetry](../visual/reference/h08.png) | The Console model for queue, export, persistence and readback |

Each frame names its canonical Tether or Console state. The renderer checks
those states at their recorded commits. Tether screenshots are linked in place.
The Console visual family comes from a separate exact visual reference commit
because the runtime gitlink predates it. Composition's seven runtime pins
remain the pins recorded in `composition.lock.json`.

## Reproduce or compare

Initialize the composition submodules. Keep a local clone of
`newdarwindev/runspindle-console` containing the reference commit from the
manifest. Use Python 3.13 with `requirements-visual.txt`, and a local
Chromium headless-shell binary matching the render profile. The profile
records the platform, browser hash, font hashes, viewport, locale and device
scale used for this candidate. Other render stacks need a separate reviewed
profile and comparison.

```sh
python3 tools/render_storyboards.py \
  --console-source /path/to/console \
  --browser /path/to/chrome-headless-shell \
  --output /path/to/empty/scratch \
  --compare visual/reference
```

The command requires committed rendering inputs, denies external page requests,
and verifies two independent renders before writing outputs to the empty
directory. It checks 320, 390, 768 and 1440 px widths, keyboard focus and
activation, and long content at 200% CSS zoom. A deliberately wide frame must
fail the layout check. The [repeat diff](../visual/reference/repeat-diff.png)
records the zero-pixel comparison. Remove the scratch directory after review.

The [evidence manifest](../visual/reference/evidence.json) includes a later
actual-render slot for each story. Review approval is pending. Actual-product
screenshots, keyboard audit of the implemented product, document slide review,
runtime behavior and live acceptance are separate evidence.

## Candidate review for retained source times

At composition revision `e4a512f`, the H01 unknown and H09 stale cards
referred to a timestamp without showing one. The revised H01 card shows the
last Tether update at 12:00:00 UTC. At the shared noon fixture clock, H09
shows the fresh host observation at 11:59:55 UTC and the stale observation
at 11:50:00 UTC. Disconnect preserves the stale source time.

The candidate was rendered twice with the pinned headless shell. Inspection
of the H01 and H09 reference frames confirmed the timestamps are visible in
their corresponding cards. Baseline acceptance remains pending review.

## Parent coverage and baseline review

[Coverage manifest](../visual/coverage.json) records the 60 issue dispositions from #30, the composition parent and five hero parents' visual criteria, and the six canonical generation families. A hero ID and state locate a frame in the scenario manifest and its named PNG in the evidence manifest. A family and state identify a canonical source at the pinned revision. Entries marked behavioral remain with their parent. Document families use their own page or slide dimensions. The family slots track later composition comparisons.

The independent review entry records acceptance of the five generated storyboard references at the tested revision and the zero-pixel threshold. The retained rendering receipt predates that decision. Reopen the affected review if its source, fixture, state vocabulary, geometry, threshold or reference bytes change. When a parent adds a visible surface, update its disposition and canonical family, or add a new state in the existing family. Record its fixture, geometry, reference and later capture slot before extending the coverage claim.

## Exact component captures and current dispositions

The [product-capture review](../visual/product-capture-review.json) separates
the approved synthetic storyboard references from captures retained by
component renderers. At the locked Tether revision, H01 has admitted, running
and unknown captures, and H07 has unknown and delivered captures. The pinned
[Tether receipt](https://github.com/newdarwindev/runspindle-tether/blob/1e8d2091c55dfad47fdc64ec2e73fcd946da9921/docs/visual-reference/evidence.json)
records approval of the synthetic renderer references. The contact sheet's
unapproved label describes local render approximations. Both composition
candidates remain marked revise because actual Slack and the end-to-end
Console/Tether state remain unobserved.

H06, H08 and H09 now link screenshots from the exact Console UI commit
`e4479e9d6403ad30326987db2ceaf61c5550500d` in
[`visual/product-captures/console-e4479e9/`](../visual/product-captures/console-e4479e9/evidence.json).
This is a synthetic, read-only observation shell, captured offline at 320, 390,
768 and 1440 CSS px. No horizontal overflow was observed; the dialog focus trap,
Escape close and focus return passed. The [manual Orca review](../visual/product-captures/console-e4479e9/screen-reader-review.json)
passed for the initial and dialog states of the synthetic Console page. The H06
capture explicitly shows no viewer opened; H08 shows synthetic stale/offline
states; H09 shows synthetic fresh/offline task and host projections. These are
captures of the implemented Console component UI, not evidence of a live
runtime, viewer, persisted telemetry, authorized host or integrated composition.

The original composition pin remains `d89ce7efd3545ba78e25452383ee88bc4c59e48f`;
the newer UI capture pin is recorded separately. All three candidates remain
revise until their live and cross-component criteria are observed. Broader
screen-reader coverage and publication approval remain unassessed.
