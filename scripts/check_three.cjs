// Evaluate the shipped browser scripts and inspect their actual draw geometry.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");
const { createHash } = require("node:crypto");
const { gunzipSync } = require("node:zlib");

function read(file) {
  return readFileSync(join(__dirname, "..", file), "utf8");
}
const page = vm.createContext({
  console,
  ArrayBuffer,
  Blob,
  atob,
  Response,
  DecompressionStream,
  TextDecoder,
  TextEncoder,
  AbortController,
  URL,
});
for (const filename of [
  "reports/assets/three.min.js",
  "reports/assets/waterline.glb.js",
  "src/barrier/three/assembly.js",
]) {
  vm.runInContext(read(filename), page, { filename });
}
const T = page.THREE;
const scene = new T.Scene();
const matrix = new T.Matrix4();
const point = new T.Vector3();
const color = new T.Color();

// Pick real vertices of the rest mesh at each station, including the two edges.
function samples(obj, xOffset, y, z) {
  assert(obj.isSkinnedMesh, obj.name);
  const positions = obj.geometry.attributes.position;
  const ids = new Map();
  for (let j = 0; j < positions.count; j++) {
    const x = positions.getX(j) - xOffset;
    if (
      Math.hypot(
        x - Math.round(x),
        positions.getY(j) - y,
        positions.getZ(j) - z,
      ) < 1e-5
    )
      ids.set(Math.round(x), j);
  }
  assert.equal(ids.size, 101, obj.name + " stations");
  return { obj, xOffset, y, z, ids };
}

function verify(file, model) {
  const run = JSON.parse(
    file.endsWith(".gz")
      ? gunzipSync(readFileSync(join(__dirname, "..", file))).toString()
      : read(file),
  );
  const assembly = page.createAssembly(scene, run, model);
  function mesh(name) {
    const obj = scene.getObjectByName(name);
    assert(obj?.visible, name);
    return obj;
  }

  const shafts = mesh("Supports");
  const screen = mesh("Okean-Net • 18 mm mesh");
  const probes = [
    samples(shafts, 0.02, -1, 0),
    samples(shafts, 0.02, 0.5, 0),
    samples(screen, 0, -0.96, 0),
    samples(screen, 0, 0.49, 0),
    samples(mesh("Upper cable"), 0, 0.49, -0.01),
    samples(mesh("Lower cable"), 0, -0.96, -0.01),
    samples(mesh("Leadline"), 0, -0.984, -0.016),
  ];
  const high = mesh("Upper bridle"),
    low = mesh("Lower bridle");
  const top = mesh("upper pin"),
    foot = mesh("lower pin");
  for (const m of [top, foot, mesh("eye"), mesh("upper eye")]) {
    m.geometry.computeBoundingBox();
    assert.equal(m.count, 6);
  }
  const rope = mesh("Mooring rope");
  const links = mesh("Chain");
  const anchor = mesh("Bed attachment points • indicative");
  const ring = mesh("Bed eyes");
  ring.geometry.computeBoundingBox();
  const linksPerElement =
    links.count /
    run.frames[0].lines.reduce((n, line) => n + line.chain_end, 0);
  assert(Number.isInteger(linksPerElement) && linksPerElement > 0);

  let sample;
  function matches(p, ref, dz, label, i) {
    const error = Math.hypot(p.x - ref[0], p.y - ref[2] - dz, p.z + ref[1]);
    if (!(error < 1e-4))
      assert.fail(`${file} frame ${sample}, ${label} ${i} off by ${error} m`);
  }
  function instance(obj, i, y, ref, dz = 0) {
    obj.getMatrixAt(i, matrix);
    point.set(0, y, 0).applyMatrix4(matrix).applyMatrix4(obj.matrixWorld);
    matches(point, ref, dz, obj.name, i);
  }
  function center(obj, i, ref) {
    obj.getMatrixAt(i, matrix);
    obj.geometry.boundingBox
      .getCenter(point)
      .applyMatrix4(matrix)
      .applyMatrix4(obj.matrixWorld);
    matches(point, ref, 0, obj.name, i);
  }
  function segment(obj, i, a, b, dz = 0) {
    instance(obj, i, -0.5, a, dz);
    instance(obj, i, 0.5, b, dz);
  }
  function paint(obj, i, hex) {
    obj.getColorAt(i, color);
    assert.equal(color.getHex(), hex, `${obj.name} ${i} highlight`);
  }

  for (const [index, frame] of run.frames.entries()) {
    sample = index + 1;
    const selected = frame.lines[index % frame.lines.length].id;
    assembly.update(frame, selected);
    scene.updateMatrixWorld(true);
    for (const [i, p] of frame.boom.entries()) {
      for (const { obj, xOffset, y, z, ids } of probes) {
        obj.getVertexPosition(ids.get(i), point).applyMatrix4(obj.matrixWorld);
        point.x -= xOffset;
        point.z -= z;
        matches(point, p, y, obj.name, i);
      }
    }
    let nextRope = 0,
      nextLink = 0;
    for (const [i, line] of frame.lines.entries()) {
      const {
        nodes,
        chain_end: cut,
        bridle_upper: upper,
        bridle_lower: lower,
      } = line;
      const post = frame.boom.find((p) => p[0] === upper[0][0]);
      assert(post);
      center(foot, i, nodes.at(-1));
      center(foot, i, lower[1]);
      center(top, i, upper[1]);
      center(mesh("eye"), i, lower[1]);
      center(mesh("upper eye"), i, upper[1]);
      segment(high, i, ...upper);
      segment(low, i, ...lower);
      instance(high, i, -0.5, post, 0.5);
      instance(low, i, -0.5, post, -1);
      if (line.id === selected) {
        paint(high, i, 0xffd04a);
        paint(low, i, 0x6cffdd);
        paint(rope, nextRope, line.anchor_site ? 0xff6247 : 0xffefce);
      }
      // The bed fitting stays behind and turns red once its chain lets go.
      instance(anchor, i * 2, -0.5, line.anchor_site || nodes[0]);
      if (line.anchor_site) paint(anchor, i * 2, 0xff6247);
      center(ring, i, [nodes[0][0], nodes[0][1], nodes[0][2] + 0.084]);
      for (let j = 1; j <= cut; j++) {
        const midpoint = nodes[j].map((v, k) => (v + nodes[j - 1][k]) / 2);
        const a = new T.Vector3();
        links.getMatrixAt(nextLink, matrix);
        a.setFromMatrixPosition(matrix);
        nextLink += linksPerElement;
        links.getMatrixAt(nextLink - 1, matrix);
        point
          .setFromMatrixPosition(matrix)
          .lerp(a, 0.5)
          .applyMatrix4(links.matrixWorld);
        matches(point, midpoint, 0, links.name, nextLink - 1);
      }
      for (let j = cut + 1; j < nodes.length; j++)
        segment(rope, nextRope++, nodes[j - 1], nodes[j]);
    }
    assert.equal(nextRope, rope.count);
    assert.equal(nextLink, links.count);
  }
  const frame = run.frames.at(-1);
  const one = frame.lines.find((l) => l.id === "O3");
  const hidden = new Set(["net", "buoys", "upper", "chain"]);
  assembly.update(frame, one.id, { solo: true, hidden });
  assert(!screen.visible && shafts.visible);
  assert(!scene.getObjectByName("lower ring").visible && foot.visible);
  assert.equal(foot.count, 1);
  center(foot, 0, one.bridle_lower[1]);
  assert(!high.visible && low.visible);
  assert.equal(links.count, 0);
  assert.equal(rope.count, one.nodes.length - one.chain_end - 1);
  assert.equal(
    scene.getObjectByName("Cable centrelines").geometry.drawRange.count,
    2 * (200 + 1 + rope.count),
  );
  assembly.update(frame, one.id, { colored: false });
  assert.equal(foot.count, 6);
  assert(screen.visible && high.visible && links.visible);
  paint(high, frame.lines.indexOf(one), 0xfe711b);
  assembly.dispose();
  assert.equal(scene.children.length, 0);
  console.log(`Verified ${run.frames.length} frames in ${file}`);
}

async function main() {
  const digest = createHash("sha256")
    .update(readFileSync(join(__dirname, "../models/waterline.blend")))
    .digest("hex");
  assert.equal(
    vm.runInContext("waterlineGLB.source", page),
    digest,
    "Refresh the Blender export with just export-three",
  );
  const model = await page.loadBlenderModel();
  assert.equal(model.bones.length, 101);
  assert.equal(model.buoy.length, 12);
  assert(model.drift.length > 0);
  for (const replay of ["sim/case1", "irregular/replay", "freeboard/case1"]) {
    verify(`data/derived/${replay}.json`, model);
  }
  verify("data/derived/failure/release-current.json.gz", model);
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
