# From the simulation to a still

[Open the waterline](../reports/three.html?case=case1&view=surface&frame=89) with the `reports/assets` folder in place. A browser with WebGL 2 can run the viewer directly from a checkout. The [Canvas replay](../reports/replay.html) is available for older devices.

## Trace a connection

For a quick comparison, open [Buoy eyes](../reports/rigging.html#buoy) and choose **Hide buoy body**. The two Blender stills have the same frame and camera. Zoom and pan to inspect either pin. The switch retains the magnification and position.

1. In **Connections**, select O3. The other mooring near the 50 m post is I1, on the opposite side of the net.
2. In **Layers**, choose **Only O3 mooring**, then switch off **Water** and **Buoy bodies**. [Open this view directly](../reports/three.html?case=case1&view=rig&leg=O3&frame=89&water=2&solo=1&hide=buoys). The upper line runs from the post top to the upper pin. The lower line runs from the post foot to the lower pin, which also takes the mooring rope.
3. Leave **Buoy eyes & pins** visible. Hide one bridle at a time to see the endpoints. Switch off **Post floats** to check how the net meets the shaft. Use **Show all** to restore the hidden parts.
4. Pick an upper tie, lower tie, rope or anchor to plot its recorded force. The chart always refers to the complete model. Hiding a line does not remove its force or recompute the sea state.
5. Choose [**Pan**](../reports/three.html?case=case1&view=surface&frame=89&drag=pan) and drag with one finger or the left mouse button to move the view without rotating it. **Orbit** rotates around the target. Shift-drag temporarily switches modes. Right-drag or a two-finger drag pans in either mode. Double-click to centre a point. Pinch, scroll or use **− / +** to zoom. **Recenter** restores the camera preset while keeping the frame and layers.
6. **Share view** saves the frame, layers, camera, drag mode, mooring, water and display settings in the link. **Blender still** uses the same camera position and target.

Press P for Pan or O for Orbit. Move the camera with W A S D or Shift + arrows. Use + and − to zoom and Home or R to recenter. Space toggles playback. The left and right arrows step one sample at a time.

A [peak excerpt](../reports/three.html?case=c-29&view=rig) opens at the saved frame nearest its strongest 240 Hz rope load, with that rope selected. **Peak pull** finds the selected component's highest 24 Hz sample within the clip. The nearest frame can differ from the numerical peak by half a frame. The [comparison study](limits.md) describes the assumptions behind the reference loads.

A [release replay](../reports/three.html?case=release-current) opens on the full reach with the loads coloured. The list beside the plot jumps to each release. The plot marks every release and the comparison load. A released leg turns grey and its bed fitting red. [The assumptions](limits.md#if-an-anchor-lets-go) explain why this is a what-if and not a prediction.

## Colour by load

In **Layers**, **Colour by load ÷ comparison** draws each member in a colour for its present force divided by a comparison load. The scale runs from teal through yellow at 50% and orange at 80% to red just below 100%. A member at or above its comparison turns magenta and thicker. The key under the view tabs names the most loaded member in the current frame, and each mooring label in **Full reach** shows its anchor's share. [Open the first crossing of the shoreward-current path](../reports/three.html?case=anchor-current-above&view=reach&load=1&frame=84).

| Member | Force | Comparison |
| --- | --- | --- |
| Bed fitting, chain and mooring rope | Resultant at the bed fitting | 58.84 kN, the unverified anchor estimate |
| Both net edge lines | Largest net tension along the reach | 156.91 kN, the catalogue strength of both longitudinal ropes together |
| Mooring rope, once a value is entered | Tension at the buoy eye | None on record |
| Upper and lower tie, once a value is entered | Tension in that tie | None on record |

In the whole-route case the legs outside the detailed section save only their rope tension, so each is drawn in one colour for that tension against the rope value, or the anchor value when none is entered.

Edit any value in the panel, or clear it to leave that member in its natural colour. With no rope value the rope follows the anchor share of its leg. The plot draws the comparison for the selected force. **Share view** keeps the setting as `load=1` and any edited values as `ref=` in kN, in the order anchor, net, rope, tie.

The colours compare simulated forces with [reference loads that are not ratings](limits.md#what-the-reference-loads-mean). Magenta marks a crossing of the entered number. It does not show that a part breaks. Only the [release replays](limits.md#if-an-anchor-lets-go) let anything go, and only anchors.

## The bay

[**Bay**](../reports/three.html?case=case1&view=bay&frame=89) pulls back to the reef, lagoon and shore around the modelled reach. Across the bay and the reef slope the bed follows the echo-sounded contours of the August 2025 survey. Beyond them it follows the CONABIO satellite depths. It is coloured by CONABIO's mapped benthic cover. The land uses the Sentinel-2 image, muted Copernicus relief and OpenStreetMap coast, buildings, roads and pools. The mapped barrier route and its 68 surface GPS marks are drawn at the waterline. The line is left open where the simulated screen stands.

Click or tap the ground to read its depth, seabed cover, latitude and longitude, and whether that cell comes from the 2025 survey or the satellite, is interpolated across a gap, is land or is drawn past the satellite's optical limit. The note under the chart gives the surveyed depth at the selected anchor beside the level depth used for the loads.

**Layers** adds a **Survey** group, off by default: 1 m depth contours, the echo and laser soundings, and a hatch over unsurveyed bed. [Open the survey view](../reports/three.html?case=case1&view=bay&frame=89&water=2&show=contours,soundings,coverage). **Level the bed under the rig** flattens the drawn bed to the model depth around the reach so the anchors sit on it. Switch it off to see the surveyed bed beneath the same rig. Links carry these choices as `show=` and `level=0`.

[**Whole barrier · Case 1**](../reports/three.html?case=route-case1&view=bay&frame=89) replaces the mapped main line with a screen that moves along its whole length on 34 assumed moorings. Its middle 100 m uses the detailed Blender rig, with the six legs there named O1 to O5 and I1 as in the pilot. The rest is drawn as a plain screen with post floats, buoys and lines. These legs rest on the surveyed bed, so the drawn bed is not levelled for this case. The [model notes](model.md#the-whole-mapped-route) list the assumptions.

The scenery feeds no calculation. Building heights, vegetation, gap fills, the offshore slope and land relief are indicative. Outside the saved wave field the sea is one depth-limited swell train with shoreline wash and whitewater added for appearance. It is not a wave transformation result.

## What the two renders share

[The Blender waterline model](../models/waterline.blend) supplies the post shafts, bindings, caps, two post floats and seams, the curved screen, lacing, edge lines, two-ring mooring body, eyes, pins and illustrative sargassum. `just export-three` exports its rest mesh, material parameters, UVs, skin weights and 101 joints with Blender's glTF exporter. The resulting GLB is in `build/three/waterline.glb`. A compressed copy in [a local script](../reports/assets/waterline.glb.js) allows the browser to load it even from a file URL.

The browser places the joints and lower buoy eyes from each saved frame. Both renders use the recorded ends of the two bridles and the rope and chain nodes. Axes in the simulation are metres along the reach, shoreward and up. Three.js uses (along, up, −shoreward). Frame zero in the viewer is frame one in Blender. A camera link stores its position and target in Three.js coordinates with vertical field of view 38° and the captured aspect ratio.

The browser draws the net weave, surface, lights, selected-line colours, chain links and bed fittings in real time. The water follows the saved wave phases. Fine ripples, refraction, light patterns and floating plants are visual details. The seaweed layout does not quantify blockage. The loads use the run's uniform depth. The drawn bed follows the survey outside a levelled pad around the reach. Both renders use straight segments for slack bridle branches, so the line shapes do not predict slack loops or chafe. Installed line lengths and eye heights still need measurements.

## Save an image

The camera button offers a PNG. A standalone copy captures the Three.js frame. With the optional renderer connected, **Blender still** also creates a Cycles image. Toggle **Show 3D preview** to compare the same viewpoint. The still omits interface labels, force colours, illustrative bed sockets and the bay scenery.

From the development shell, use a link produced by **Share view**. The last three arguments are optional and set output, width in pixels and samples.

```sh
just render-view 'PASTE_SHARE_LINK_HERE' build/inspection.png 1600 36
```

The command parses the link locally. It reads the corresponding record in `reports/assets/cases` and never downloads the link. Case 1, the SWAN D waterline film and the free-heave example use their own animated scenes. Other frames are posed on the waterline model with the saved post, line and eye positions. Cycles rebuilds a single wave surface across the reach and uses Blender's glass and sky shaders. Its lighting and reflections can differ from the browser preview.

## Optional Tailscale renderer

A static copy already includes the full interactive viewer. To add GPU or CPU stills, serve a separate copy of the site on a private Tailscale host. Keep private inputs, machine configuration and the checkout's Git metadata outside that copy.

On the same host, save a local TOML file under `build/`. Set `origin` to the exact HTTP origin of the site using the host's Tailscale IPv4 address and static server port. Set `port` to a fresh, unused high port for the renderer. The following shell example assumes the static site's port is in `SITE_PORT`.

```sh
mkdir -p build
cat > build/cycles.toml <<EOF
origin = "http://$(tailscale ip -4):${SITE_PORT}"
port = $(python -c 'import secrets; print(49152 + secrets.randbelow(16384))')
threads = 4
samples = 16
size = 1280
cuda = false
EOF
just render-service build/cycles.toml
```

In a second shell, run `just link-renderer build/cycles.toml build/site` after copying the latest static files into `build/site`. This writes the renderer port only to the deployed viewer. Run it again after refreshing that copy. The page and the service must be reachable from the viewing device. CUDA is optional and requires a working local Cycles CUDA installation.

Restrict access to trusted tailnet devices. Any device allowed to call the service can consume render time. The endpoint checks the destination address, client range, HTTP host and origin. It accepts only a small set of typed camera and visibility options for local cases. It has no file picker, arbitrary URL fetch, client-controlled output path or arbitrary command. It runs one job at a time, bounds the image size and keeps the last six successful results in memory. Keep it off the public internet.

## Regeneration and checks

- `just waterline` rebuilds the source scene and refreshes its GLB. `just export-three` alone re-exports an edited scene.
- On Linux, `nix run .#check-viewer` opens the packaged page in headless Chromium. It checks that mouse and touch panning move the camera and target together, that links preserve the camera and layers, that the bay view reports a depth and levels the bed, and that every anchor remains selectable on phone and desktop layouts.
- `just three` resamples the site scenery into `reports/assets/site.js` and packages the saved replays. `just verify-three` checks the Blender source hash and uses Three.js to evaluate actual skinned vertices, pin centres and line segments across three animations.
- `just vendor-three` rebuilds the pinned, locally served Three.js, glTF loader, environment and orbit controls. The [MIT license](../reports/assets/three.LICENSE.txt) travels with the bundle.
- `just verify-blender` and `just verify-movies` check scene and film outputs separately.
