/* global THREE */
"use strict";
// A whole-route run outside its detailed 100 m section: the screen, post floats and every other leg.
function createRoute(scene, run) {
  const T = THREE;
  const spec = run.assumptions;
  const rig = spec.bridle;
  const start = run.route.section_first_node;
  const end = start + run.frames[0].boom.length - 1;
  const first = run.frames[0].route;
  const nodes = first.boom.length;
  const legs = first.lines.length;
  const along = first.lines[0].nodes.length;
  const outside = (i) => i < start || i >= end;
  const root = new T.Group();
  root.name = "Whole barrier";

  const strip = new T.BufferGeometry();
  const ribbon = new Float32Array(nodes * 6);
  const tint = new Float32Array(nodes * 8);
  const faces = [];
  const rim = [];
  for (let i = 0; i < nodes; i++) {
    tint.set([0.75, 0.2, 0.06, 0.34, 0.1, 0.09, 0.11, 0.42], i * 8);
    if (i + 1 < nodes && outside(i)) {
      const a = 2 * i;
      faces.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);
      rim.push(a, a + 2);
    }
  }
  strip.setAttribute("position", new T.BufferAttribute(ribbon, 3));
  strip.setAttribute("color", new T.BufferAttribute(tint, 4));
  strip.setIndex(faces);
  const screen = new T.Mesh(
    strip,
    new T.MeshStandardMaterial({
      vertexColors: true,
      transparent: true,
      side: T.DoubleSide,
      roughness: 0.9,
      depthWrite: false,
    }),
  );
  const edge = new T.BufferGeometry();
  edge.setAttribute("position", strip.getAttribute("position"));
  edge.setIndex(rim);
  const top = new T.LineSegments(
    edge,
    new T.LineBasicMaterial({ color: 0xff6a1f, fog: false }),
  );

  // One float stack every 2.5 m, as on the detailed posts.
  const posts = [];
  for (let at = start % 2.5; at <= nodes - 1; at += 2.5)
    if (at < start || at > end) posts.push(at);
  const floats = new T.InstancedMesh(
    new T.SphereGeometry(0.15, 10, 8),
    new T.MeshStandardMaterial({ color: 0xf2600f, roughness: 0.55 }),
    posts.length,
  );
  const buoys = new T.InstancedMesh(
    new T.SphereGeometry(rig.float_diameter_m / 2, 14, 10),
    new T.MeshStandardMaterial({ color: 0xf2600f, roughness: 0.5 }),
    legs,
  );
  const squash = (2 * rig.float_height_m) / rig.float_diameter_m;

  const reach = new T.BufferGeometry();
  const rope = new Float32Array(legs * (along - 1) * 6);
  const shade = new Float32Array(rope.length);
  const grey = new T.Color(0x50505a),
    tan = new T.Color(0xaf9567),
    load = new T.Color();
  reach.setAttribute("position", new T.BufferAttribute(rope, 3));
  reach.setAttribute("color", new T.BufferAttribute(shade, 3));
  const lines = new T.LineSegments(
    reach,
    new T.LineBasicMaterial({ vertexColors: true }),
  );
  const ties = new T.BufferGeometry();
  const tie = new Float32Array(legs * 12);
  ties.setAttribute("position", new T.BufferAttribute(tie, 3));
  const bridles = new T.LineSegments(
    ties,
    new T.LineBasicMaterial({ color: 0xfe711b }),
  );
  for (const part of [screen, top, floats, buoys, lines, bridles]) {
    part.frustumCulled = false;
    root.add(part);
  }

  const matrix = new T.Matrix4();
  const put = (array, at, [x, y, z], lift = 0) => {
    array[at] = x;
    array[at + 1] = z + lift;
    array[at + 2] = -y;
  };
  function update(frame, { hidden = new Set(), solo = false, gauge } = {}) {
    const state = frame.route;
    for (let i = 0; i < nodes; i++) {
      put(ribbon, i * 6, state.boom[i], spec.freeboard_m);
      put(ribbon, i * 6 + 3, state.boom[i], -spec.draft_m);
    }
    strip.getAttribute("position").needsUpdate = true;
    posts.forEach((at, k) => {
      const a = state.boom[Math.floor(at)],
        b = state.boom[Math.ceil(at)],
        f = at % 1;
      floats.setMatrixAt(
        k,
        matrix
          .makeScale(1, 1.6, 1)
          .setPosition(
            a[0] + f * (b[0] - a[0]),
            a[2] + f * (b[2] - a[2]) + 0.28,
            -a[1] - f * (b[1] - a[1]),
          ),
      );
    });
    floats.instanceMatrix.needsUpdate = true;
    state.lines.forEach((leg, k) => {
      const [x, y, z] = leg.buoy;
      buoys.setMatrixAt(
        k,
        matrix.makeScale(1, squash, 1).setPosition(x, z, -y),
      );
      const share = gauge?.leg(leg);
      if (share != null) load.setHex(gauge.color(share));
      for (let j = 0; j < along - 1; j++) {
        const at = (k * (along - 1) + j) * 6;
        put(rope, at, leg.nodes[j]);
        put(rope, at + 3, leg.nodes[j + 1]);
        // Thinned nodes: the chain ends a third of the way up each leg.
        const c = share != null ? load : j < (along - 1) / 3 ? grey : tan;
        c.toArray(shade, at);
        c.toArray(shade, at + 3);
      }
      const head = leg.post;
      put(tie, k * 12, head);
      put(tie, k * 12 + 3, leg.buoy, rig.eye_above_center_m);
      put(tie, k * 12 + 6, head, -spec.freeboard_m - spec.draft_m);
      put(tie, k * 12 + 9, leg.buoy, -rig.eye_below_center_m);
    });
    buoys.instanceMatrix.needsUpdate = true;
    reach.getAttribute("position").needsUpdate = true;
    reach.getAttribute("color").needsUpdate = true;
    top.material.color.setHex(
      gauge?.net == null ? 0xff6a1f : gauge.color(gauge.net),
    );
    ties.getAttribute("position").needsUpdate = true;
    screen.visible = !hidden.has("net");
    top.visible = !hidden.has("edge");
    floats.visible = !hidden.has("floats");
    buoys.visible = !solo && !hidden.has("buoys");
    lines.visible = !solo && !(hidden.has("rope") && hidden.has("chain"));
    bridles.visible = !solo && !(hidden.has("upper") && hidden.has("lower"));
  }
  function dispose() {
    scene.remove(root);
    for (const part of root.children) {
      part.geometry.dispose();
      part.material.dispose();
      if (part.isInstancedMesh) part.dispose();
    }
    root.clear();
  }
  update(run.frames[0]);
  scene.add(root);
  return { update, dispose };
}
