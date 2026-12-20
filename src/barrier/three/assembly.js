/* global THREE, waterlineGLB */

// One shared rest rig. The scenarios supply poses, never replacement hardware.
async function loadBlenderModel() {
  const bytes = Uint8Array.from(atob(waterlineGLB.data), (c) =>
    c.charCodeAt(0),
  );
  const stream = new Blob([bytes])
    .stream()
    .pipeThrough(new DecompressionStream("deflate"));
  const glb = await new Response(stream).arrayBuffer();
  const model = await new THREE.GLTFLoader().parseAsync(glb, "");
  const rig = model.scene.children.find((group) =>
    group.children.some((o) => o.isSkinnedMesh),
  );
  const parts = rig.children.filter((o) => o.isSkinnedMesh);
  const net = parts.find((o) => o.userData.layer === "net");
  const bones = net.skeleton.bones;
  const buoy = [],
    drift = [];
  model.scene.traverse((o) => {
    if (o.userData.layer === "rafts") drift.push(o);
    if (["hardware", "buoys"].includes(o.userData.layer)) buoy.push(o);
  });
  for (const obj of parts) {
    obj.frustumCulled = false;
    obj.name = obj.userData.part;
  }
  // Blender's procedural weave uses UV metres. glTF flips V on export.
  // Integrate strand coverage over the pixel to avoid moiré at reach scale.
  net.material = new THREE.ShaderMaterial({
    side: THREE.DoubleSide,
    transparent: true,
    depthWrite: false,
    forceSinglePass: true,
    vertexShader: `
      #include <common>
      #include <skinning_pars_vertex>
      varying vec2 phase;
      void main(){
        vec2 tex=vec2(uv.x,(1.-uv.y)*.65)/.018;
        phase=vec2(tex.x+tex.y,tex.x-tex.y);
        #include <skinbase_vertex>
        #include <begin_vertex>
        #include <skinning_vertex>
        gl_Position=projectionMatrix*modelViewMatrix*vec4(transformed,1.);
      }`,
    fragmentShader: `
      varying vec2 phase;
      const float strand=.123;
      vec2 integral(vec2 u){return floor(u)*strand+min(fract(u),vec2(strand));}
      void main(){
        vec2 w=max(fwidth(phase),vec2(.0001));
        vec2 u=fract(phase);
        vec2 c=(integral(u+.5*w)-integral(u-.5*w))/w;
        c=mix(c,vec2(strand),smoothstep(vec2(.62),vec2(1.15),w));
        float coverage=1.-(1.-c.x)*(1.-c.y);
        gl_FragColor=vec4(vec3(1.,.98,.90),coverage);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
  net.renderOrder = -1;
  return { rig, parts, bones, buoy, drift };
}

// Replay metres [along reach, shoreward, up] become Three.js [X, Y, Z].
function createAssembly(scene, run, model) {
  const T = THREE;
  const spec = run.assumptions;
  const first = run.frames[0];
  const legs = first.lines.length;
  if (
    model.bones.length !== first.boom.length ||
    model.bones.some((b, i) => parseFloat(b.userData.name) !== first.boom[i][0])
  )
    throw new Error(
      "This simulation has different screen stations from the Blender model.",
    );
  const root = new T.Group();
  root.name = "Okean-Net • 100 m";
  root.add(model.rig);
  const up = new T.Vector3(0, 1, 0);
  const identity = new T.Quaternion();
  const turn = new T.Quaternion().setFromAxisAngle(up, Math.PI / 2);
  const axis = new T.Vector3(),
    position = new T.Vector3(),
    size = new T.Vector3();
  const rot = new T.Quaternion(),
    matrix = new T.Matrix4();
  const colors = new Map();
  function paint(hex) {
    if (!colors.has(hex)) colors.set(hex, new T.Color(hex));
    return colors.get(hex);
  }
  const hardware = new T.MeshStandardMaterial({
    roughness: 0.32,
    metalness: 0.69,
  });
  const cord = new T.MeshStandardMaterial({ roughness: 0.64 });
  const batches = [];
  function instances(geometry, material, capacity, name) {
    const mesh = new T.InstancedMesh(geometry, material, capacity);
    mesh.name = name;
    mesh.count = 0;
    mesh.frustumCulled = false;
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
    root.add(mesh);
    return mesh;
  }
  function batch(layer, name, geometry, material, capacity) {
    const mesh = instances(geometry, material, capacity, name);
    mesh.userData.layer = layer;
    mesh.setColorAt(0, paint(0xffffff));
    mesh.instanceColor.setUsage(T.DynamicDrawUsage);
    batches.push(mesh);
    return mesh;
  }
  const marker = model.buoy.map((o) =>
    batch(o.userData.layer, o.userData.part, o.geometry, o.material, legs),
  );
  const sprigs = new Map();
  for (const source of model.drift) {
    for (const part of source.children) {
      const key = part.geometry;
      if (!sprigs.has(key))
        sprigs.set(key, { geometry: key, material: part.material, poses: [] });
      sprigs.get(key).poses.push(source);
    }
  }
  for (const group of sprigs.values()) {
    group.mesh = instances(
      group.geometry,
      group.material,
      group.poses.length,
      "Sargassum",
    );
    group.mesh.count = group.poses.length;
  }
  let lastFrame, lastWater;
  function rafts(frame, sea, show) {
    for (const { mesh } of sprigs.values()) mesh.visible = show;
    if (!show || (lastFrame === frame && lastWater === sea)) return;
    lastFrame = frame;
    lastWater = sea;
    const t = frame.t_s;
    for (const { mesh, poses } of sprigs.values()) {
      for (const [j, o] of poses.entries()) {
        const { station, phase, drift } = o.userData;
        const i = Math.floor(station);
        const a = frame.boom[i],
          b = frame.boom[i + 1];
        const x = station + 0.018 * Math.cos(1.1 * t + phase);
        const y =
          a[1] +
          (b[1] - a[1]) * (station - i) +
          drift +
          0.018 * Math.sin(2 * t + phase);
        position.set(x, sea.elevation(x, y) + 0.004, -y);
        mesh.setMatrixAt(j, matrix.compose(position, o.quaternion, o.scale));
      }
      mesh.instanceMatrix.needsUpdate = true;
    }
  }
  // Line segments use the actual endpoints in each replay frame.
  const tube = new T.CylinderGeometry(1, 1, 1, 12);
  const upper = batch("upper", "Upper bridle", tube, cord, legs);
  const lower = batch("lower", "Lower bridle", tube, cord, legs);
  const moorings = batch(
    "rope",
    "Mooring rope",
    tube,
    cord,
    first.lines.reduce((n, l) => n + l.nodes.length - 1 - l.chain_end, 0),
  );
  // Interlock alternating oval links along each sampled chain element.
  const linksPerNode = Math.max(
    1,
    Math.round(spec.chain_m / spec.chain.elements / 0.145),
  );
  const linkPitch = spec.chain_m / spec.chain.elements / linksPerNode;
  const linkRadius = 0.03;
  const gauge = spec.chain.diameter_m / 2;
  const linkGeometry = new T.TorusGeometry(linkRadius, gauge, 5, 12);
  linkGeometry.rotateZ(Math.PI / 12);
  const vertices = linkGeometry.getAttribute("position");
  for (let i = 0; i < vertices.count; i++) {
    const y = vertices.getY(i);
    vertices.setY(i, y + Math.sign(y) * (linkPitch / 2 + gauge - linkRadius));
  }
  const links = batch(
    "chain",
    "Chain",
    linkGeometry,
    hardware,
    linksPerNode * first.lines.reduce((n, l) => n + l.chain_end, 0),
  );
  const shackle = batch("chain", "Chain terminals", tube, hardware, legs);
  const anchor = batch(
    "anchors",
    "Bed attachment points • indicative",
    tube,
    hardware,
    2 * legs,
  );
  const eyeGeometry = new T.TorusGeometry(0.08, 0.018, 7, 18);
  const anchorRing = batch("anchors", "Bed eyes", eyeGeometry, hardware, legs);
  // Unlit sleeves colour each member by its share of a comparison load.
  const glow = new T.MeshBasicMaterial({ toneMapped: false, fog: false });
  const sleeves = batch(
    "loads",
    "Load colours",
    tube,
    glow,
    3 * legs +
      2 * (first.boom.length - 1) +
      first.lines.reduce((n, l) => n + l.nodes.length - 1, 0),
  );
  let loads = null;
  function sleeve(share, a, b, radius, offset = 0) {
    const r = share == null ? 0 : loads.width(radius, share);
    if (!r) return;
    const mark = cursor;
    segment(sleeves, loads.color(share), a, b, r, offset);
    cursor = mark;
  }
  const twists = new T.Quaternion();
  function place(mesh, hex, x, y, z, sx = 1, sy = 1, sz = 1, q = identity) {
    matrix.compose(position.set(x, y, z), q, size.set(sx, sy, sz));
    mesh.setMatrixAt(mesh.count, matrix);
    mesh.setColorAt(mesh.count++, paint(hex));
  }
  // A one-pixel centreline keeps subpixel cables readable at reach scale.
  const capacity =
    2 *
    (2 * (first.boom.length - 1) +
      first.lines.reduce((n, l) => n + l.nodes.length + 1, 0));
  const lineGeometry = new T.BufferGeometry();
  const attribute = () =>
    new T.BufferAttribute(new Float32Array(3 * capacity), 3).setUsage(
      T.DynamicDrawUsage,
    );
  const lineXYZ = attribute(),
    lineRGB = attribute();
  lineGeometry.setAttribute("position", lineXYZ);
  lineGeometry.setAttribute("color", lineRGB);
  const lines = new T.LineSegments(
    lineGeometry,
    new T.LineBasicMaterial({
      vertexColors: true,
      fog: false,
      toneMapped: false,
    }),
  );
  lines.name = "Cable centrelines";
  lines.frustumCulled = false;
  root.add(lines);
  let cursor = 0;
  function segment(mesh, hex, a, b, r, offset = 0) {
    if (mesh && !mesh.visible) return;
    const x = a[0],
      y = a[2] + offset,
      z = -a[1];
    const dx = b[0] - x,
      dy = b[2] - a[2],
      dz = -b[1] - z;
    lineXYZ.setXYZ(cursor, x, y, z);
    lineXYZ.setXYZ(cursor + 1, b[0], b[2] + offset, -b[1]);
    const c = paint(hex);
    lineRGB.setXYZ(cursor++, c.r, c.g, c.b);
    lineRGB.setXYZ(cursor++, c.r, c.g, c.b);
    if (!mesh) return;
    axis.set(dx, dy, dz);
    const length = axis.length();
    if (length < 1e-7) return;
    rot.setFromUnitVectors(up, axis.multiplyScalar(1 / length));
    if (mesh === links) {
      twists.copy(rot).multiply(turn);
      const pitch = length / linksPerNode;
      for (let j = 0; j < linksPerNode; j++) {
        const t = (j + 0.5) / linksPerNode;
        place(
          links,
          hex,
          x + t * dx,
          y + t * dy,
          z + t * dz,
          1,
          pitch / linkPitch,
          1,
          links.count % 2 ? twists : rot,
        );
      }
    } else
      place(mesh, hex, x + dx / 2, y + dy / 2, z + dz / 2, r, length, r, rot);
  }

  function mooring(line, highlighted) {
    const { nodes, chain_end: cut, bridle_upper: hi, bridle_lower: lo } = line;
    // A released leg keeps its bed fitting where the chain let go.
    const site = line.anchor_site;
    const share = loads?.of(line);
    // Load colours keep red for the scale, so a loose leg turns grey.
    const loose = site ? (loads ? 0x9aa5b1 : 0xff6247) : 0;
    const tint = (kind, hex) =>
      share?.[kind] == null ? hex : loads.color(share[kind]);
    const p = lo[1];
    for (const part of marker) place(part, 0xffffff, p[0], p[2], -p[1]);
    const radius = spec.bridle.diameter_m / 2;
    if (upper.visible) sleeve(share?.upper, ...hi, radius);
    if (lower.visible) sleeve(share?.lower, ...lo, radius);
    segment(
      upper,
      tint("upper", highlighted ? 0xffd04a : 0xfe711b),
      ...hi,
      radius,
    );
    segment(
      lower,
      tint("lower", highlighted ? 0x6cffdd : 0xfe711b),
      ...lo,
      radius,
    );
    for (let j = 1; j < nodes.length; j++) {
      if (j <= cut) {
        if (links.visible)
          sleeve(share?.anchor, nodes[j - 1], nodes[j], -1.5 * linkRadius);
        segment(
          links,
          tint("anchor", loose || (highlighted ? 0x8cd1ff : 0x50505a)),
          nodes[j - 1],
          nodes[j],
        );
      } else {
        if (moorings.visible)
          sleeve(share?.rope, nodes[j - 1], nodes[j], spec.rope.diameter_m / 2);
        segment(
          moorings,
          tint("rope", loose || (highlighted ? 0xffefce : 0xaf9567)),
          nodes[j - 1],
          nodes[j],
          spec.rope.diameter_m / 2,
        );
      }
    }
    place(
      shackle,
      0x748998,
      nodes[cut][0],
      nodes[cut][2],
      -nodes[cut][1],
      0.038,
      0.065,
      0.038,
    );
    const [x, y, z] = site || nodes[0];
    place(
      anchor,
      site ? 0xff6247 : tint("anchor", highlighted ? 0x8cd1ff : 0x748998),
      x,
      z + 0.016,
      -y,
      0.13,
      0.032,
      0.13,
    );
    place(anchor, 0x252633, x, z + 0.044, -y, 0.065, 0.043, 0.065);
    place(anchorRing, 0xc1cbd1, nodes[0][0], nodes[0][2] + 0.084, -nodes[0][1]);
  }
  function update(
    frame,
    selectedID,
    { hidden = new Set(), solo = false, colored = true, gauge: next } = {},
  ) {
    cursor = 0;
    loads = next || null;
    for (const obj of [...batches, ...model.parts])
      obj.visible = !hidden.has(obj.userData.layer);
    for (const mesh of batches) mesh.count = 0;
    for (const [i, p] of frame.boom.entries()) {
      model.bones[i].position.set(p[0], p[2], -p[1]);
      if (i && !hidden.has("edge")) {
        const pull = loads?.net;
        const edge = (hex) => (pull == null ? hex : loads.color(pull));
        for (const height of pull == null ? [] : [0.49, -0.984])
          sleeve(pull, frame.boom[i - 1], p, 0.012, height);
        segment(null, edge(0xf53806), frame.boom[i - 1], p, 0, 0.49);
        segment(null, edge(0x29232a), frame.boom[i - 1], p, 0, -0.984);
      }
    }
    for (const line of frame.lines)
      if (!solo || line.id === selectedID)
        mooring(line, colored && line.id === selectedID);
    for (const mesh of batches) {
      mesh.instanceMatrix.needsUpdate = true;
      mesh.instanceColor.needsUpdate = true;
    }
    lineGeometry.setDrawRange(0, cursor);
    lineXYZ.needsUpdate = lineRGB.needsUpdate = true;
  }

  function dispose() {
    scene.remove(root);
    for (const obj of root.children) if (obj.isInstancedMesh) obj.dispose();
    for (const item of [
      lineGeometry,
      lines.material,
      hardware,
      cord,
      glow,
      tube,
      linkGeometry,
      eyeGeometry,
    ])
      item.dispose();
    root.clear();
  }
  update(first);
  scene.add(root);
  return { update, rafts, dispose };
}
