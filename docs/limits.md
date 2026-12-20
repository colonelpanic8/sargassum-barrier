# Load comparisons along ten weather paths

[Explore all cases](../reports/limits.html) · [See the rigging](../reports/cutaway.png) · [Compare freeboard](freeboard.md)

Six paths reach the assumed anchor load below the estimated wave-breaking height. A seventh crosses only beyond that estimate. No path reaches the combined catalogue strength of the longitudinal ropes. **The search locates simulated load crossings. It cannot establish the weather that will damage the installed barrier.** All results depend on the [illustrative 100 m reach](model.md). The search keeps the anchors fixed. [A separate what-if](#if-an-anchor-lets-go) releases each anchor at the comparison load. Nothing else can break.

## What the reference loads mean

| Component | Comparison load | Evidence and interpretation |
| --- | ---: | --- |
| Any one anchor | 6 metric tons-force = 58.8399 kN | An earlier unverified spreadsheet summary mentions “estimated 6 tons” for a 10 in × ¾ in stainless wedge anchor in limestone. The [input record](../data/barrier-inputs.json) contains no test, loading direction, definition of working or ultimate load, or unit convention. This is a hypothetical value applied to the magnitude of simultaneous horizontal and vertical anchor forces. |
| Both longitudinal ropes together | 16 metric tons-force = 156.9064 kN | The [Okeanis SP_01.1 sheet](https://www.hmbsargassumproject.com/_files/ugd/fd8bb9_9fdc9390262d4241ad8267faa61b8c91.pdf) lists 16 Tn total breaking strength, 8 Tn per longitudinal rope. The model uses one combined axial member. The division between the actual ropes is unknown. An unequal split can place one rope under greater load. |

The conversion assumes 9.80665 kN per metric ton-force. Neither value rates a bridle, mooring rope, buoy, connector or chain. The viewer leaves those comparisons blank until the reader supplies a value.

## Anchor resultant against 58.84 kN

Case 1 has a regular 2 m wave with a 5 s period, shoreward 1.5 m/s current and 15 m/s wind, and 20% blockage. It gives 29.37 kN at O3 with coincident components of 28.84 kN horizontally and 5.59 kN vertically. Except where indicated, other conditions remain at Case 1. In the last column H and V are the two components at the upper endpoint. Negative current runs seaward.

| Test | Last below → first at or above | Resultant, kN | Leg | H / V, kN | Interpretation |
| --- | --- | ---: | --- | --- | --- |
| [Shoreward current](../reports/crossings/anchor-current.html) | 2.5 → 2.5625 m/s | 57.10 → 59.15 | O3 | 58.15 / 10.84 | Peak screen offset 20.7 m |
| [Seaward current alone](../reports/crossings/anchor-reverse_current.html) | −1.625 → −1.6875 m/s | 58.16 → 62.73 | I1 | 61.80 / 10.75 | No wind or waves. Offset 31.1 m exceeds the 20 m offshore anchor alignment. |
| [Seaward current with waves and wind](../reports/crossings/anchor-opposing_current.html) | −1.375 → −1.4375 m/s | 56.46 → 60.75 | I1 | 60.06 / 9.15 | Offset 28.9 m. The load initially falls as the flow reverses. |
| [Wave height at 8 s](../reports/crossings/anchor-height_T8.html) | 3.875 → 3.9375 m | 58.53 → 59.46 | O3 | 58.14 / 12.44 | Below the 5.42 m breaking estimate. An Ursell number of 42.0 indicates large nonlinear effects are possible. |
| [Wave height at 5 s](../reports/crossings/anchor-height_T5.html) | 4.375 → 4.4375 m | 57.95 → 59.23 | O3 | 57.99 / 12.03 | **Both points exceed the 4.16 m breaking estimate.** At 4 m, the largest tested height below it, the peak was 52.81 kN. |
| [Combined, 20% blocked](../reports/crossings/anchor-combined.html) | ×1.4125 → ×1.43125 | 58.82 → 60.39 | O3 | 59.25 / 11.69 | 2.86 m wave at 5.98 s, 2.15 m/s current, 21.5 m/s wind |
| [Combined, 60% blocked](../reports/crossings/anchor-combined_blocked.html) | ×1.125 → ×1.15 | 56.54 → 59.06 | O3 | 58.05 / 10.89 | 2.30 m wave at 5.36 s, 1.725 m/s current, 17.25 m/s wind |
| Period from 3.5 to 12 s, height 2 m | Below throughout | max 35.97 | O3 | — | Largest at 12 s. Longer periods at this depth deserve a nonlinear wave treatment. |
| Wind from 15 to 40 m/s | Below throughout | max 32.50 | O3 | — | Wind acts on the exposed 0.5 m of screen independently of wave growth. |
| Blockage from 20 to 100% | Below throughout | max 58.32 | O3 | — | Within 0.9% of the comparison at full blockage. Physical uncertainty is much larger. |

Only one inshore leg resists seaward motion in this reach. The two seaward thresholds are especially sensitive to the assumed geometry. The anchor feels upward pull at each upper endpoint. Local rock resistance under the combined load, chain touchdown and actual load sharing need field verification.

## Combined longitudinal force

The largest combined force was 131.51 kN, about 84% of the 156.91 kN comparison, at scale 1.8 on the 20% blocked path. That point has a 3.6 m wave every 6.71 s, current of 2.7 m/s and wind of 27 m/s. The highest seaward-current case with waves gives 127.05 kN. Case 1 gives 56.66 kN.

[The other comparison loads](../reports/limits.html#scan) use the same points. In particular, 78.4532 kN represents one rope's catalogue strength under an extreme assumption that it takes the entire combined force. That comparison is first crossed between 2 and 2.25 m/s of shoreward current, 60% and 80% blockage, or 3 and 3.5 m of regular wave height at either test period. All 100 results are available in [levels.csv](../data/derived/limits/levels.csv).

## If an anchor lets go

[Watch the shoreward-current sequence](../reports/three.html?case=release-current) · [Compare all eleven](../reports/limits.html#release)

`just failure` repeats the seven regular-wave crossings and the four half-hour seas that reached 58.84 kN, with one added rule. When the resultant at a bed fitting reaches that load, MoorDyn detaches the chain and the calculation continues with the loose end. **The release load is the same unverified estimate. These runs show how the modelled reach sheds load after a release. They cannot say when or whether an installed anchor lets go.**

| Replay | Releases, seconds into the clip | Outcome in the clip | Peak net tension, kN |
| --- | --- | --- | ---: |
| [Shoreward current, 2.5625 m/s](../reports/three.html?case=release-current) | O3 3.34 · O2, O4 7.73 · O1, O5 13.43 · I1 28.90 | All six | 138.72 |
| [8 s waves, 3.9375 m](../reports/three.html?case=release-height_T8) | O3 3.02 · O2, O4 10.67 · O1, O5 35.55 · I1 56.72 | All six | 138.99 |
| [5 s waves, 4.4375 m](../reports/three.html?case=release-height_T5) | O3 3.28 · O2, O4 8.06 · O1, O5 22.64 · I1 43.35 | All six. **Beyond the breaking estimate.** | 144.79 |
| [Combined, 20% blocked, ×1.43125](../reports/three.html?case=release-combined) | O3 3.02 · O2, O4 8.63 · O1, O5 20.12 · I1 37.80 | All six | 139.09 |
| [Combined, 60% blocked, ×1.15](../reports/three.html?case=release-combined_blocked) | O3 3.38 · O2, O4 8.25 · O1, O5 18.57 · I1 40.42 | All six | 135.51 |
| [Seaward current alone, −1.6875 m/s](../reports/three.html?case=release-reverse_current) | I1 2.00 | The five offshore legs catch the reach about 55 m seaward at up to 15.8 kN each | 89.28 |
| [Seaward current with waves and wind, −1.4375 m/s](../reports/three.html?case=release-opposing_current) | I1 5.15 | The five offshore legs catch it at up to 22.4 kN each | 86.41 |
| [Sea B, seed 43](../reports/three.html?case=release-b-43), from 649 s | O3 4.38 | The other five hold for 46 s. O4 reaches 53.2 kN. | 103.58 |
| [Sea C, seed 17](../reports/three.html?case=release-c-17), from 9 s | O3 4.00 · O2 4.21 · O4 4.72 · O1 15.10 · O5 34.44 · I1 58.35 | All six | 138.69 |
| [Sea C, seed 29](../reports/three.html?case=release-c-29), from 49 s | O2 4.03 · O3 51.42 | Four hold to the end of the clip, 9 s later. O4 reaches 44.3 kN. | 117.64 |
| [Sea C, seed 43](../reports/three.html?case=release-c-43), from 268 s | O4 4.05 · O3 4.89 · O2 25.13 | O1, O5 and I1 hold for 35 s. O5 reaches 50.1 kN. | 128.83 |

In all five shoreward regular cases the first release starts a sequence. The centre leg goes first, then its two neighbours, then the two end legs. The reach drifts shoreward until the single inshore leg comes taut and that anchor releases too. The screen ends 69 to 78 m from its line. During the sequence the net tension reaches 135 to 145 kN, 86 to 92% of the 156.91 kN comparison for both longitudinal ropes. The largest value with fixed anchors was 131.51 kN. With a seaward current only the inshore anchor releases. The reach swings about 55 m seaward before the five offshore legs take the load. The irregular seas range from one release to all six. A clip follows at most 60 s, so later releases in a half-hour record are not counted.

- The rule is checked at 240 Hz. It is armed 2 s into a regular-wave recording and from the start of a half-hour record. The steady seaward current already holds 62.72 kN when the rule is armed, so I1 releases at once. Every other release is within 0.16% of the load.
- All six anchors use the same value, and a release is instant and complete. Identical legs under symmetric forcing therefore release in pairs. Real fittings differ, can drag and can weaken under repeated loading.
- The two ends of the 100 m reach are free. Neighbouring sections neither restrain a drifting reach nor inherit its load. The bottom is flat at 7.1 m with no reef, shoal or shore to ground on.
- A loose chain slides without seabed friction. Its submerged weight is about 0.3 kN, small beside the loads here.
- Ropes, bridles, the net, buoys and connectors cannot break. [Colour by load](interactive.md#colour-by-load) shows how close each one comes to a load the reader enters. The [files](../data/derived/failure/README.md) list every release with both force components.

## How the search works

The [solver](../src/barrier/simulate.py) couples MoorDyn-C to the screen, independently moving buoys, each with an upper and a lower fitting, and [paired tension-only branches](../src/barrier/bridle.py). Each test starts with 80 s of settling, including a 20 s ramp. The recording lasts at least 10 s and at least two complete periods, rounded up to a whole second. Loads are captured at 240 Hz with 0.26 ms maximum internal line step. Surge and immersion diagnostics use 12 Hz.

The [search](../src/barrier/limits.py) follows the signed order in [limits.json](../data/limits.json). On each combined path a scale factor multiplies height, current and wind. Its square root multiplies period. All forcing is normal to the barrier. The program counts changes of side and flags falls above 1% on the grid, then bisects the first crossing interval three times. The endpoints are adjacent tested values. A narrow excursion between sampled points could go undetected. Each of the seven crossing paths changes side once. The path with current opposing the waves first drops from about 0.21 kN at zero current to 0.13 kN at −0.25 m/s.

[The 107 evaluations](../data/derived/limits/evaluations.csv) cover 79 distinct weather settings plus 28 numerical checks. [The brackets](../data/derived/limits/brackets.csv) include both components of the coincident anchor force. [The seven least severe combinations](../data/derived/limits/minimal.csv) have no tested crossing with the same current sign, no higher height, period, absolute current, wind and blockage, and at least one lower input. This ranking treats longer periods as more severe for comparison only. The seven combinations include the flagged 5 s extrapolation. They give no unique minimum over arbitrary directions and combinations of weather.

[The numerical checks](../data/derived/limits/numerics.csv) repeat both ends of all seven anchor crossings. Halving both time steps changes the anchor peaks by at most 19 N. Increasing settling to 120 s changes them by at most 389 N, with the largest change beyond the breaking estimate. All 14 endpoints stay on their original side of the reference. On the combined 20% path, the lower endpoint is only 15 N below the reference at the usual step and 6 N below it at half steps. This is far smaller than the uncertainty in the reference and inputs. At 4.4375 m and 5 s the contact peak between a mooring buoy and post drops from 608 N to zero with longer settling. Treat that contact load as unresolved.

## Where the assumptions become important

- At depth d = 7.1 m the viewer flags height H at or above the smaller of 0.142 L tanh(kd) and 0.78 d. L = 2π/k uses the linear dispersion relation. These [two approximate breaking criteria](https://ic-coast.com/tools/shoaling/) do not account for the site slope or wave–current interaction. Exceedances remain visible for audit and are excluded from the headline count.
- The [Ursell parameter](https://upload.wikimedia.org/wikipedia/commons/1/1c/Shore_protection_manual_-_USACE-p16021coll11-1939.pdf#page=81) is H L²/d³. A value above 25 triggers an additional caution here. It is a screening choice. Smaller values do not establish linear accuracy. Regular wave heights describe individual waves. [Directional sea states](../data/derived/longrun/README.md) use a separate spectral calculation.
- The screen follows the surface, even when a mooring buoy goes under. The [freeboard study](freeboard.md) instead lets posts move vertically. Blockage increases drag through a linear mixture. Current is applied to the screen and buoys. Line-node hydrodynamics, breaking-wave impact, second-order drift, reflection, neighbouring reaches and end restraints remain uncertain or absent.

Run `just limits 3` followed by `just crossings 3` from the checkout. `just failure 3` then rebuilds the release replays from the saved crossings and half-hour records. The search reuses evaluations when the solver, layout, bathymetry, input settings and numerical parameters still match. Use the website to compare loads without rewriting the archive. For a fresh refinement change the appropriate `level_N` in the configuration and rerun both commands. The paired replays verify the simulated peak and the side of the reference at both endpoints.
