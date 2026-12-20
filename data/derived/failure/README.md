# Anchor release what-if

[Read the assumptions](../../../docs/limits.md#if-an-anchor-lets-go) · [Compare the sequences](../../../reports/limits.html#release) · [Open one in 3D](../../../reports/three.html?case=release-current)

Each run repeats a case that reached the hypothetical 58.84 kN anchor comparison. An anchor releases its chain when its resultant reaches that load. These are conditional sequences from the illustrative reach. They are not failure predictions.

- [summary.csv](summary.csv) has one row per run with its weather, the number of anchors released, the clip length, the largest net tension and rope tension within the clip, and the largest screen offset in the last frame. `record_start_s` locates a half-hour clip in its 1,800 s record.
- [releases.csv](releases.csv) has one row per release in order. `t_s` is seconds into the clip and `record_s` is seconds into the full record. The resultant and its horizontal and vertical components are in newtons at the 240 Hz step that triggered the release.
- Each `release-*.json.gz` holds the 24 Hz replay frames in the same layout as the [regular cases](../sim/case1.json). A released leg carries `anchor_site`, the position of its bed fitting. The first chain node is then the loose end.

Run `just failure 3` after `just limits`, `just crossings` or `just longrun` changes a crossing.
