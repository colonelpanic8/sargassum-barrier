set shell := ["bash", "-euo", "pipefail", "-c"]

default:
    @just --list

# Inspect the April layout and available depth coverage.
overview:
    python -m barrier overview

# Write the survey tables and GIS features.
export:
    python -m barrier export

# Regenerate the standalone map.
map:
    python -m barrier.map

# Compare the regional weather records and write the June dashboard.
weather:
    python -m barrier.weather

# Calculate nearshore wave transformation along the pilot transect.
transect:
    python -m barrier.transect

# Recompute all five cases or pass one case name for a quick iteration.
simulate case="":
    python -m barrier.simulate {{ if case == "" { "" } else { "--case " + quote(case) } }}

# Move the whole mapped route on assumed moorings and cut its middle 100 m for the viewer.
route case="case1":
    python -m barrier.route {{ quote(case) }}

# Compare custom regular wave, wind, current and blockage cases locally.
scenarios csv="data/examples/weather-cases.csv" seconds="10":
    OPENBLAS_NUM_THREADS=1 python -m barrier.scenarios {{ quote(csv) }} --duration {{ quote(seconds) }}

# Drive mooring dynamics with seeded spectra from the bathymetric transect.
irregular jobs="1":
    OPENBLAS_NUM_THREADS=1 python -m barrier.irregular --jobs {{ quote(jobs) }}
    just replay

# Track six mooring ropes, anchors, bridle branches and the screen for 30 minutes per seed.
longrun jobs="1":
    OPENBLAS_NUM_THREADS=1 python -m barrier.longrun --jobs {{ quote(jobs) }}
    just loads

# Reproduce and verify solver motion around each full-record peak.
peaks jobs="1":
    OPENBLAS_NUM_THREADS=1 python -m barrier.peaks --jobs {{ quote(jobs) }}
    just replay

# Rebuild the load histories from archived numerical traces.
loads:
    python -m barrier.loads

# Compare vertical screen motion with the surface-following baseline.
freeboard jobs="1":
    OPENBLAS_NUM_THREADS=1 python -m barrier.freeboard --jobs {{ quote(jobs) }}
    just replay
    just clearance

# Rebuild the freeboard viewer with no new simulations.
clearance:
    python -m barrier.clearance

# Find conditional load crossings, reusing archived evaluations for unchanged inputs.
limits jobs="1":
    OPENBLAS_NUM_THREADS=1 python -m barrier.limits --jobs {{ quote(jobs) }}
    just screening

# Inspect the tested load crossings and change the comparison level offline.
screening:
    python -m barrier.screening

# Reproduce paired 3D motion immediately before and after each reference crossing.
crossings jobs="1":
    OPENBLAS_NUM_THREADS=1 python -m barrier.crossings --jobs {{ quote(jobs) }}
    just screening
    just three

# Replay each anchor-load crossing with anchors that let go at the comparison load.
failure jobs="1":
    OPENBLAS_NUM_THREADS=1 python -m barrier.failure --jobs {{ quote(jobs) }}
    just three

# Rebuild the interactive cross-section from the transect and archived runs.
waves:
    python -m barrier.waves

# Bundle the existing load histories into an offline 3D replay.
replay:
    python -m barrier.replay
    just three

# Build the offline WebGL viewer and its individual case files.
# Trace the 2025 Media Luna contours from the plan in data/incoming.
media-luna-contours:
    nix run .#media-luna-contours

three:
    python -m barrier.site_view
    python -m barrier.three_view

# Extract the skinned Blender model, its materials and floating rafts.
export-three:
    blender -b --factory-startup -noaudio models/waterline.blend --python-exit-code 1 --python scripts/export_three.py

# Render a shared Three.js camera and layer selection locally in Cycles.
render-view url output="build/inspection.png" width="1600" samples="36":
    blender -b --factory-startup -noaudio -t 2 --python-exit-code 1 --python scripts/render_view.py -- {{ quote(url) }} --output {{ quote(output) }} --width {{ quote(width) }} --samples {{ quote(samples) }}

# Start an optional private endpoint for on-demand Blender stills.
render-service config:
    python -m scripts.render_service {{ quote(config) }}

# Enable the render button in a published site copy.
link-renderer config site:
    python -m scripts.render_service {{ quote(config) }} --link {{ quote(site) }}

# Rebuild the local Three.js dependency from its pinned archive.
vendor-three:
    bash scripts/vendor_three.sh

# Compare the rendered Three.js mesh, lines and fittings to the saved frames.
verify-three:
    node --check src/barrier/three/viewer.js
    node --check src/barrier/three/sea.js
    node --check src/barrier/three/site.js
    node --check src/barrier/three/route.js
    node scripts/check_three.cjs

# Repeat the numerical convergence checks, limiting cases and parameter variations.
validate jobs="1":
    python -m barrier.validation --jobs {{ quote(jobs) }}

# Rebuild the survey, weather and simulation reports without rendering.
build: export map weather simulate route replay waves loads clearance screening film

# Prepare metric coordinates and a texture for Blender.
scene:
    mkdir -p models reports
    python -m barrier scene

# Rebuild the four-scene survey and render the annotated views.
blender: scene
    blender -b --factory-startup -noaudio --python-exit-code 1 --python scripts/build_blender.py
    blender -b models/half-moon-bay.blend --python-exit-code 1 --python scripts/build_reach_overlay.py
    cp build/reach/half-moon-bay.blend models/half-moon-bay.blend
    blender -b models/half-moon-bay.blend --python-exit-code 1 --python scripts/check_blender.py

# Rebuild the baked Cycles scene from the existing Case 1 samples.
waterline: scene
    blender -b --factory-startup -noaudio --python-exit-code 1 --python scripts/build_waterline.py
    blender -b models/waterline.blend --python-exit-code 1 --python scripts/check_waterline.py
    just export-three

# Bake the heave sensitivity case and the top-to-water measurement at 13 m.
heave-blender: scene
    just _bake data/derived/freeboard/case1.json free-heave

# Build and verify a fresh Blender file for one custom scenario.
custom-waterline source: scene
    just _bake {{ quote(source) }} ""

_bake source name:
    #!/usr/bin/env bash
    set -euo pipefail
    log="$(mktemp)"
    trap 'rm -f "$log"' EXIT
    blender -b --factory-startup -noaudio --python-exit-code 1 --python scripts/build_waterline.py -- {{ quote(source) }} | tee "$log"
    model="$(sed -n 's/^CUSTOM_WATERLINE=//p' "$log")"
    test -s "$model"
    blender -b "$model" --python-exit-code 1 --python scripts/check_waterline.py -- {{ quote(source) }}
    if [[ -n {{ quote(name) }} ]]; then
      cp "$model" "models/{{ name }}.blend"
      cp "$(dirname "$model")/waterline.png" "reports/{{ name }}.png"
    fi
    echo "$model"

# Bake the irregular-wave excerpt with its directional water surface.
irregular-blender: scene
    BARRIER_WAVES=irregular blender -b --factory-startup -noaudio --python-exit-code 1 --python scripts/build_waterline.py
    cp build/irregular-blender/waterline.blend models/irregular.blend
    cp build/irregular-blender/waterline.png reports/irregular.png
    BARRIER_WAVES=irregular blender -b models/irregular.blend --python-exit-code 1 --python scripts/check_waterline.py

# Check all saved geometry and frame samples without rendering.
verify-blender: scene
    blender -b models/half-moon-bay.blend --python-exit-code 1 --python scripts/check_blender.py
    blender -b models/waterline.blend --python-exit-code 1 --python scripts/check_waterline.py
    BARRIER_WAVES=irregular blender -b models/irregular.blend --python-exit-code 1 --python scripts/check_waterline.py
    blender -b models/free-heave.blend --python-exit-code 1 --python scripts/check_waterline.py -- data/derived/freeboard/case1.json

# Render 240 frames of the saved animation and produce a portable H.264 movie.
movie:
    blender -b models/waterline.blend --python-exit-code 1 --python scripts/render_replay.py
    just encode

# Render the 20-second directional wave excerpt.
movie-irregular:
    blender -b models/irregular.blend --python-exit-code 1 --python scripts/render_replay.py
    just encode-irregular

encode:
    just _encode movie waterline 240 16

encode-irregular:
    just _encode movie-irregular irregular 480 21

_encode folder name frames quality:
    test -s build/{{ folder }}/0{{ frames }}.png
    ffmpeg -loglevel error -y -framerate 24 -start_number 1 -i build/{{ folder }}/%04d.png -frames:v {{ frames }} -c:v libx264 -crf {{ quality }} -pix_fmt yuv420p -movflags +faststart build/{{ name }}.mp4
    test "$(ffprobe -v error -select_streams v:0 -show_entries stream=nb_frames -of csv=p=0 build/{{ name }}.mp4)" = {{ frames }}
    mv build/{{ name }}.mp4 reports/{{ name }}.mp4
    just film

# Generate the map shot for the composite film at 24 fps.
film-site: scene
    blender -b models/half-moon-bay.blend -t 4 --python-exit-code 1 --python scripts/film_site.py

# Show both buoy attachments over one simulated wave period with the water cut away.
movie-cutaway: scene
    blender -b --factory-startup -noaudio -t 2 --python-exit-code 1 --python scripts/render_cutaway.py
    cp build/motion-cutaway/cutaway.mp4 reports/rigging.mp4

# Combine bay, moving bridle diagram, synchronized waterline and load histories.
combined: film-site
    OPENBLAS_NUM_THREADS=1 python -m barrier.movie

# Decode all films and check sample counts and cadence.
verify-movies:
    python scripts/verify_movies.py

# Refresh the synchronized trace for the matching rendered movie.
film:
    python -m barrier.film

# Inspect the packaged Blender geometry and simulation offline.
open-three:
    python -c "import pathlib, webbrowser; webbrowser.open(pathlib.Path('reports/three.html').resolve().as_uri() + '?case=case1&view=surface&frame=89')"

open-heave:
    blender models/free-heave.blend

open-survey:
    blender models/half-moon-bay.blend

open-irregular:
    blender models/irregular.blend

open-waterline:
    blender models/waterline.blend

# Derive reference drag and rope tables from the published analogues.
laboratory:
    python -m barrier.laboratory

# Fetch public documents, original diagrams and photographs into an ignored directory.
references:
    python scripts/fetch_references.py

# Make a private working copy of the field register.
register:
    python -m barrier.register --output data/incoming/field-verification.csv

verify-data:
    sha256sum --check --quiet data/sources/checksums.sha256

doctor:
    python scripts/doctor.py

fmt:
    alejandra flake.nix nix
    ruff format src scripts tests
    ruff check --fix src scripts tests

fmt-check:
    alejandra --check flake.nix nix
    ruff format --check src scripts tests

lint:
    ruff check src scripts tests
    ty check src scripts tests

[positional-arguments]
test *selection:
    python -m pytest -q "$@"

smoke:
    python scripts/doctor.py --ci

check: fmt-check lint verify-data smoke test verify-three
