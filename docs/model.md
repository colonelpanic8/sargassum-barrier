# How the barrier model works

This is a test of the modelling workflow and of sensitivity to assumptions. The current calculation has six idealized mooring legs and a flexible 100 m screen. A second calculation repeats that leg pattern along [the whole mapped route](#the-whole-mapped-route) at assumed positions. There is no line-by-line model of the installation as built. The results cannot support anchor sizing, working loads, removal criteria, navigation or failure forecasts.

## Evidence and geometry

The [source catalogue](../data/README.md) identifies the data, extraction windows and time references. The [reported configuration](../data/barrier-inputs.json) keeps the owner's inputs, details inferred in an earlier discussion and the supplier dimensions separate. The [numerical inputs](../data/illustrative-reach.json) include assumed geometry, material properties and cases.

The 68 April map positions are surface fixes. The 58 candidate labels, eight station labels and two unclassified entries are interpretations. The 2022 proposal and July 2023 installation are separate records. Neither identifies today's connections. We use the nearest point on the relevant drawn route for a distance check. Under the restrictive assumption that a surface mark is vertically above an anchor, 31 candidates exceed a 35 m straight horizontal span to the route. With 1.17 m of horizontal bridle reach, 26 exceed 36.17 m. With the sketch’s longer rope, 14 exceed 41.17 m. The [map](../reports/site.html) and [offset table](../data/derived/offset-check.csv) let you audit these comparisons. They ignore vertical separation, stretch, sag and drift of the barrier. No offset confirms a connection. The [verification register](../data/templates/README.md) can record field matches.

The survey uses WGS 84 / UTM zone 16N, EPSG:32616. Blender's metric scene subtracts 468200 m east and 2256100 m north for precision. Z is positive up. GPS markers lie at the nominal water surface. The native 4 m satellite pixels supply seabed elevations where present. The raster's vertical reference is unspecified. The overview exaggerates vertical relief eight times. Of 233 echo soundings, 177 overlap this grid and their mean absolute elevation difference is 1.166 m. Shared validation data, vertical references and survey dates limit the interpretation of this statistic. The model preserves gaps in coverage.

The pilot starts at chainage 285.830 m, centred on the mapped main route. Its local X runs along the 100 m chord toward grid bearing 37.45534°, Y is positive toward shore and Z is up. Depths at the five stations are 6.9, 7.0, 7.1, 7.2 and 7.2 m. MoorDyn uses the median, a **flat 7.1 m bottom**. The survey terrain underneath the animated overlay is context. Individual anchors do not follow the gridded relief.

| Assumed element | Representation |
| --- | --- |
| Offshore legs O1–O5 | X = 0, 25, 50, 75, 100 m. Bottom ends at Y = −20 m. |
| Inshore leg I1 | Opposes O3 at X = 50 m. Bottom end at Y = +20 m. |
| One mooring | Fixed bed anchor → 10 m of chain in five elements → free 2 kg junction → 25 m of rope in ten elements → moving eye under a dedicated buoy. |
| Chain | 3 kg/m, equivalent diameter 22 mm, EA 20 MN. Hydraulic diameter and bar diameter are different quantities. |
| Rope | 0.42 kg/m, diameter 22 mm, EA 0.9 MN. No measured wet cyclic force–extension curve. |
| Bridle | Two 1.25 m ties per buoy, post top to upper fitting and post foot to lower fitting. Axial rigidity EA 300 kN and axial damping 700 N·s/m per tie. |
| Separate mooring buoy | Twin 0.54 m diameter × 0.16 m tall oblate floats with 50 L combined displacement. Eyes 0.22 m above and 0.40 m below the stack centre, 9 kg dry mass, 26 kg added inertia, drag coefficient 0.9. |
| Screen | 1 m draft, 0.5 m freeboard, combined longitudinal EA 1.4 MN, axial damping 12 kN·s, effective inertia 65 kg/m. |
| Bed anchors | Fixed. Only the [release what-if](limits.md#if-an-anchor-lets-go) lets a chain detach, at the hypothetical 58.84 kN comparison. |
| Ends | Free in Y except for their moorings. Half a station's local loading width at each end. No adjoining spans or shore fixity. |

### Reading the sketch

The [assembly](../reports/rigging.html) follows the owner's clarification. The net is attached continuously to the full height of every post. The upper branch runs from the top of the post to the upper fitting on a dedicated buoy. The lower branch runs from the bottom of the post to the lower fitting. The outgoing mooring rope attaches there as shown in the [cross-section](../reports/cutaway.png). The centre post has two such systems, with separate buoys on opposite sides. The screen's own floats sit on its posts. The sketch gives 0.50 m freeboard, 1.00 m draft, 30 m of outgoing rope, 10 m of chain and nominal 25 m outer and 100 m inner spacing. The written account gives approximately 25 m of rope and 75 m inner spacing. The baseline uses 25 m rope and the [sensitivity study](freeboard.md) also tests 30 m. One interior opposing leg in a short reach cannot reproduce the load sharing of either inshore spacing along the installation.

The sketch does not dimension either short branch or the separation of the two buoy fittings. Equal lengths and a 0.62 m separation are assumptions. The 50 L buoy estimate comes from an earlier summary of an unavailable spreadsheet. The stem length, float shape, branch properties and contact response need measurement. The [field register](../data/templates/README.md) records them separately.

At initialization, each branch spans (1.50 − 0.62)/2 = 0.44 m vertically and √(1.25² − 0.44²) = 1.17 m horizontally. The upper and lower eyes start 0.06 m above and 0.56 m below still water. The straight anchor-to-lower-eye distance is √(18.83² + 6.54²) = 19.93 m. A 35 m leg at that elevation spans at most 34.38 m horizontally. The offshore buoy can travel about 15.55 m toward shore before this simple straight-span estimate is reached. Sag, seabed contact and stretch change the response. This choice explains much of the large movement even in light weather. Offsets are measured from the original straight line, including the mean shift. They are not oscillation amplitudes.

## From waves to drag

[Regular cases](../src/barrier/simulate.py) interpret the entered pair as a **single 2 m crest-to-trough wave with period 5 s directly at the reach**. This is a repeatable comparison. Significant height Hs and peak period Tp describe a spectrum, so this convention cannot represent all waves in that sea state. [SWAN cases](../data/derived/transect/README.md) instead prescribe local boundary spectra 356 m seaward. The [irregular-wave archive](../data/derived/irregular/README.md) describes the transfer to individual waves. The nearest regional wave grid is about 11 km away. A gap in depth coverage separates it from this transect. No June 2024 event or offshore record was used as a boundary condition.

In water depth d, solve ω² = g k tanh(kd). For a single normally incident wave with amplitude a = H/2,

```text
η(y,t) = a cos(k y − ω t)
u(y,t) = a ω cosh(k(d − draft/2)) / sinh(kd) × cos(k y − ω t)
```

For irregular seas sum the individual components with their own phases and wavenumber vectors, projecting velocity onto the shoreward normal. The horizontal speed is taken at half the draft below still water. For each 1 m node spacing use the signed velocity relative to the screen. Forces per metre are

```text
Uwater = current + u − screen velocity
Uair   = wind − screen velocity
Cwet   = (1 − b) × 0.25 + b × 1.10
Fwater = ½ × 1025 × draft     × Cwet × Uwater × |Uwater|
Fair   = ½ × 1.225 × freeboard × 0.25 × Uair   × |Uair|
```

The blockage fraction b is loaded depth divided by draft, 0.20 in the baseline. This linear mixture uses gross panel area. It has no measured site calibration. The assumed wind is 15 m/s and the current is 1.5 m/s, both toward shore. No separate force is added for the reported wave power. As a check, a regular 2 m wave at 5 s in still water of depth 7.1 m gives wavelength 33.82 m, group velocity 4.66 m/s and energy flux ρgH²Cg/8 ≈ **23.45 kW/m**. This calculation and the reported 5 kW/m have different or unknown definitions. Resolving the difference requires the source spectrum and measurement location. See the [flux calculation](../data/derived/validation/wave-power.json), [USACE Coastal Engineering Manual](https://usace.contentdm.oclc.org/digital/api/collection/p266001coll1/id/2320/download#page=162) and [linear wave theory](https://www.govinfo.gov/content/pkg/GOVPUB-TD2-PURL-gpo161099/pdf/GOVPUB-TD2-PURL-gpo161099.pdf#page=126).

## Coupling and checks

The [screen](../src/barrier/simulate.py) has 101 nodes with fixed X. Their Z follows the local wave surface in the regular and directional baseline runs. The [freeboard experiment](freeboard.md) solves vertical motion separately. Each neighbouring pair of current length L, reference length Δx and length rate L′ carries max(0, [EA(L − Δx) + damping × L′] / Δx). The Y components act equally and oppositely on adjacent nodes.

For each [bridle](../src/barrier/bridle.py), let l be the current branch length and l₀ the unloaded length. The tension vanishes for l ≤ l₀. Otherwise it is max(0, EA(l − l₀)/l₀ + c dl/dt). Upper and lower forces act along their own chords. Each branch pulls equally and oppositely at its two ends. The solver sums the forces on each post and each buoy. The two eyes translate together on an upright shaft. The constraint prevents pitch, so the calculation cannot resolve rotation or bending loads on the fittings. The buoy and post can press together on the slack side. A unilateral spring and damper (65 kN/m, 1.4 kN·s/m) start at a horizontal separation of 0.44 m. This is a numerical approximation to contact.

At each update the screen moves under drag, chord forces and bridle and contact reactions. The six mooring buoys independently move across the reach in Y and vertically in Z. Each buoy remains upright and its X stays at its post station. The forces include both branch reactions, contact, the previous rope reaction, weight, hydrostatic lift from the immersed portions of the two assumed ellipsoids, and quadratic drag. The vertical water-speed estimate follows the surface encountered by the moving eye. The integrator updates velocities before positions. [MoorDyn-C](../src/barrier/mooring.py) advances along each lower eye trajectory and returns rope forces for the next update. See the [MoorDyn input conventions](https://moordyn.readthedocs.io/en/latest/inputs.html).

The standard coupling interval is 1/240 s. The integrator passes a maximum MoorDyn time step of 1/4080 s. A half-cosine ramp over 20 s is included in the 80 s discarded warm-up. Slack legs can produce a catenary initialization warning. The convergence comparison includes a 120 s warm-up to check for residual start-up effects. Motion and line-end tensions in the replays are sampled at 24 Hz.

| Regular case | Rope at lower eye | Anchor | Upper bridle | Lower bridle | Net axial | Largest offset |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Light weather, 0.5 m wave, 0.2 m/s current, 5 m/s wind | 0.64 kN | 0.62 kN | 0.09 kN | 0.64 kN | 3.97 kN | 16.16 m |
| Clean mesh, b = 0 | 20.23 kN | 20.18 kN | 14.97 kN | 6.12 kN | 42.67 kN | 18.37 m |
| Case 1, b = 0.20 | 29.42 kN | 29.37 kN | 21.29 kN | 9.53 kN | 56.66 kN | 19.01 m |
| Heavy blockage, b = 0.60 | 44.77 kN | 44.72 kN | 31.23 kN | 15.77 kN | 77.82 kN | 19.95 m |
| Shorter mooring, 24 m rope | 29.62 kN | 29.57 kN | 21.61 kN | 9.39 kN | 56.72 kN | 17.97 m |

The [table](../data/derived/sim/summary.csv) contains separate maxima over ten simulated seconds. They need not occur at the same instant. Top tension is the magnitude at the rope's upper end. Anchor tension is the magnitude at the fixed end of the chain. Its horizontal component is a magnitude and vertical is signed positive up. The net row is the largest combined longitudinal force in any model segment. This calculation gives no load split between individual tension ropes. The [supplier sheet](https://www.hmbsargassumproject.com/_files/ugd/fd8bb9_9fdc9390262d4241ad8267faa61b8c91.pdf) lists 16 Tn combined for both longitudinal ropes. It gives no installed anchor capacity. Do not divide that figure by the plotted loads to compute a safety factor.

[Checks and perturbations](../data/derived/validation/sweep.csv) separate numerical errors from input uncertainty.

- With current only, the calculated mean screen drag is 48.431 kN, matching ½ × 1025 × 100 × 0.42 × 1.5² N. Still water leaves 3.2 N of peak top tension in this slack geometry.
- Case 1 mean screen drag is 61.705 kN. The mean signed sum of drag and post reactions is 0.49 N over two periods. This is a sampled time average. Instantaneous acceleration is nonzero. The largest downward load from a mooring assembly on a post is 5.47 kN.
- Halving both time steps changes the peak from 29.422 to 29.424 kN. Using 0.5 m screen spacing with a smaller coupling step gives 29.408 kN. The net peak axial tension moves from 56.66 to 57.31 kN. A coarse 5 m screen gives only 50.53 kN.
- Halving and doubling the assumed rope EA gives peaks of 25.65 and 32.15 kN. Using the sketch’s 30 m rope yields 28.51 kN and an offset of 24.21 m.
- Varying both bridle lengths from 1.10 to 1.55 m changes the lower-branch peak from 10.14 to 8.83 kN, even though the rope at the eye remains near 29 kN. A single rope reading can therefore conceal a material change in branch load.
- A 0.75 m/s reversed current alone puts the 12.40 kN peak at I1. In this short model one inshore leg can take most of the reverse load. This is particularly sensitive to the missing neighbouring spans.

The [long records](../data/derived/longrun/README.md) compare 24 Hz and 240 Hz peaks and different observation windows. The [conditional load search](limits.md) brackets reference crossings. The [freeboard study](freeboard.md) tests a change in function that can occur even without a material break.

## The whole mapped route

`just route` moves the 670 m of the mapped main line that fits whole 1 m stations about its midpoint. It exists to show the complete barrier responding. Every leg position is assumed.

| Assumed element | Representation |
| --- | --- |
| Screen | 671 posts at 1 m on the mapped line, with the pilot's stiffness, damping, inertia and drag. |
| Legs | The pilot pattern repeated from the route midpoint: 27 offshore legs every 25 m and 7 inshore legs every 100 m, none within 5 m of an end. Anchors lie 20 m from the line along its local normal. |
| Bed | Each anchor takes the depth between the August 2025 echo-sounded contours at its own position, 5.2 to 9.5 m. Its chain lies on a flat bed at that depth. Depth along the screen is 5.7 to 8.8 m. The satellite raster is the fallback beyond the contours, which no assumed leg or post reaches. |
| Motion | Every post moves along the pilot's shoreward axis and follows the passing surface. Posts do not slide along the route. |
| Forcing | Current, wind and one regular wave travel along that same axis. Drag uses the flow component normal to the local screen, which turns up to 5° from the pilot. The wavenumber uses the median 7.6 m depth. Amplitude is capped at 0.39 times the local depth, which Case 1 never reaches. |
| Ends | Free except for their legs, with 10 m of screen beyond the last one. No terminal anchor or shore connection. |

MoorDyn has a single flat bed, so each leg is lowered by the difference between that level and its own anchor depth, then raised again in the saved positions. A common direction of travel keeps the kinks in the mapped line from stretching the net as it surges. It also removes any load path along the barrier through its curvature.

In Case 1 the offshore rope peaks range from 21.7 kN at the northern end leg to 32.1 kN. The inshore legs stay slack and the net peaks at 60.3 kN. On the satellite depths the same legs gave 21.0 to 30.9 kN and 59.2 kN. The pilot gives 29.4 kN and 56.7 kN for the same weather on its flat 7.1 m bed. [Leg peaks](../data/derived/route/case1-legs.csv) list every assumed position and depth. To replace the rule, list measured legs under `moorings` in the [route inputs](../data/illustrative-route.json) with an ID, side, chainage from the southern end and optional rope, chain and offset lengths, then rerun. The saved case keeps the middle 100 m in the pilot's layout for the [viewer](interactive.md#the-bay) and thins the other 28 legs for drawing. Free heave and directional seas are not available along the route.

## What remains unresolved

The main films prescribe the height of each post at the passing surface. This assumes sufficient flotation and vertical response even at short wavelengths. The optional heave model has no measured response curve. Neither formulation captures post rotation, panel deformation over the height, hydrodynamic net lift, entrained biomass transport, wave inertia force on the screen, second-order drift or transmitted/reflected wave solution. MoorDyn calculates line dynamics and contact with a flat bed. The interactive viewer draws the surveyed bay around the reach as scenery and levels the drawn bed to this depth under the rig. The August 2025 echo-sounded contours put the reach at 7.6–7.7 m and the O3 anchor at about 7.7 m, against the 7.1 m model depth. The pilot's loads still use the flat 7.1 m bed until its runs are repeated. Only the whole-route case reads the 2025 depths. Ambient current and waves act on the screen and mooring buoys and reach the lines through their moving eyes. They are not separately applied to submerged line nodes. SWAN omits current and uses a one-dimensional bed. The imposed current therefore has no effect on dispersion or refraction. Linear kinematics are particularly questionable for the larger, longer waves in shallow water. View these runs as sensitivity experiments.

The [saved scenes](../models/) use the same solver samples as the [3D replay](../reports/replay.html). For the individual waterline films, video frame 1 corresponds to sample 0. In the [36 s combined film](../reports/barrier.html) the waterline shot starts 12 seconds in, immediately after six seconds of the same simulation at the centre post. The final inclusive solver sample is available in Blender and omitted from the MP4. Sargassum fragments, material texture, reflections and short ripples are visual detail. The water mesh check measures numerical reproduction of the specified surface. It cannot establish field accuracy.

A useful calibration dataset would pair verified bottom and surface connections with installed lengths, preloads, chain touchdown, wet rope force–extension data, float displacement, submerged panel area and fouling photographs. Time-align tension on several neighbouring legs with local directional waves, water level and current at the screen. Keep separate time intervals for tuning and checking the response. Installation limits require qualified engineering review of components and direction-dependent anchor resistance.
