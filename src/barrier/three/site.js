/* global THREE, barrierSite */

// Surveyed relief and mapped surroundings in reach metres [along, shoreward, up].
// Scenery only. The loads come from a uniform depth and never read this terrain.
async function loadSite() {
  const site = barrierSite;
  async function unpack(text, Type) {
    const bytes = Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
    const stream = new Blob([bytes])
      .stream()
      .pipeThrough(new DecompressionStream("deflate"));
    return new Type(await new Response(stream).arrayBuffer());
  }
  const picture = new Image();
  picture.src = site.image;
  const [cm, kind, classes, weights] = await Promise.all([
    unpack(site.grid.height_cm, Int16Array),
    unpack(site.grid.kind, Uint8Array),
    unpack(site.grid.cover, Uint8Array),
    unpack(site.cover.weights, Uint8Array),
    picture.decode(),
  ]);
  const height = Float32Array.from(cm, (v) => v / 100);
  return { ...site, height, kind, classes, weights, picture };
}

function createSite(scene, site, ripples) {
  const T = THREE;
  const LAND = 2;
  const { x0, y0, step, nx, ny } = site.grid;
  const { height, kind, classes } = site;
  const width = nx * step,
    length = ny * step;
  const clamp = T.MathUtils.clamp;
  let depth = 7.1,
    level = 1,
    span = [-35, 35];

  function cell(x, y) {
    const u = clamp((x - x0) / step, 0, nx - 1.001),
      v = clamp((y - y0) / step, 0, ny - 1.001);
    return [Math.floor(u), Math.floor(v), u % 1, v % 1];
  }
  function surveyed(x, y) {
    const [i, j, u, v] = cell(x, y);
    const k = j * nx + i;
    return (
      (height[k] * (1 - u) + height[k + 1] * u) * (1 - v) +
      (height[k + nx] * (1 - u) + height[k + nx + 1] * u) * v
    );
  }
  function nearest(values, x, y) {
    const [i, j, u, v] = cell(x, y);
    return values[(j + Math.round(v)) * nx + i + Math.round(u)];
  }
  // The simulated moorings rest on a plane. Blend the relief into it around the rig.
  function pad(x, y) {
    const d = Math.hypot(
      Math.max(-15 - x, x - 115, 0),
      Math.max(-span[1] - y, y + span[0], 0),
    );
    return level * (1 - T.MathUtils.smoothstep(d, 0, 40));
  }
  function shown(x, y) {
    return T.MathUtils.lerp(surveyed(x, y), -depth - 0.045, pad(x, y));
  }
  function inside(x, y) {
    return (
      x >= x0 && x <= x0 + width - step && y >= y0 && y <= y0 + length - step
    );
  }
  function describe(x, y) {
    const [a, bx, by, c, dx, dy] = site.frame.geographic;
    const type = nearest(kind, x, y);
    return {
      x,
      y,
      height: surveyed(x, y),
      kind: type,
      cover: site.cover.names[nearest(classes, x, y)] || null,
      longitude: a + bx * x + by * y,
      latitude: c + dx * x + dy * y,
    };
  }

  // The same aerial haze as the relief, in place of the underwater scene fog.
  function distant(material) {
    material.fog = false;
    material.onBeforeCompile = (shader) => {
      shader.fragmentShader = shader.fragmentShader.replace(
        "#include <tonemapping_fragment>",
        `gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(.69,.86,.92), 1.-exp(-.00026*length(vViewPosition)));
        #include <tonemapping_fragment>`,
      );
    };
    return material;
  }
  const root = new T.Group();
  root.name = "Half Moon Bay";
  const group = (name) => {
    const g = new T.Group();
    g.name = name;
    root.add(g);
    return g;
  };

  // One vertex per surveyed cell, with a far skirt that repeats the edge.
  const reach = 6000;
  const cols = nx + 2,
    rows = ny + 2;
  const position = new Float32Array(cols * rows * 3);
  const fill = new Float32Array(cols * rows);
  for (let j = 0; j < rows; j++)
    for (let i = 0; i < cols; i++) {
      const gi = clamp(i - 1, 0, nx - 1),
        gj = clamp(j - 1, 0, ny - 1);
      const n = j * cols + i,
        k = gj * nx + gi;
      const x =
        x0 + gi * step + (i === 0 ? -reach : i === cols - 1 ? reach : 0);
      const y =
        y0 + gj * step + (j === 0 ? -reach : j === rows - 1 ? reach : 0);
      position.set([x, height[k], -y], 3 * n);
      fill[n] = kind[k] === 1 || kind[k] === 3 ? 1 : 0;
    }
  const faces = new Uint32Array((cols - 1) * (rows - 1) * 6);
  for (let j = 0, f = 0; j < rows - 1; j++)
    for (let i = 0; i < cols - 1; i++) {
      const a = j * cols + i,
        b = a + cols;
      faces.set([a, a + 1, b, b, a + 1, b + 1], f);
      f += 6;
    }
  const relief = new T.BufferGeometry();
  relief.setAttribute("position", new T.BufferAttribute(position, 3));
  relief.setAttribute("fill", new T.BufferAttribute(fill, 1));
  relief.setIndex(new T.BufferAttribute(faces, 1));
  relief.computeVertexNormals();

  const image = new T.Texture(site.picture);
  image.colorSpace = T.SRGBColorSpace;
  image.needsUpdate = true;
  const cover = new T.DataTexture(site.weights, site.cover.nx, site.cover.ny);
  cover.magFilter = cover.minFilter = T.LinearFilter;
  cover.needsUpdate = true;

  // For the sea shader: depth below still water in 0.1 m steps, and the least
  // depth a shoreward wave has already crossed, averaged along the reach.
  const sounding = new Uint8Array(nx * ny * 2);
  const crossed = new Float32Array(nx).fill(25.5),
    sums = new Float32Array(nx + 1);
  for (let j = 0; j < ny; j++) {
    for (let i = 0; i < nx; i++) {
      const d = clamp(-height[j * nx + i], 0, 25.5);
      crossed[i] = Math.min(crossed[i], d);
      sums[i + 1] = sums[i] + crossed[i];
      sounding[2 * (j * nx + i)] = Math.round(d * 10);
    }
    for (let i = 0; i < nx; i++) {
      const lo = Math.max(0, i - 5),
        hi = Math.min(nx, i + 6);
      sounding[2 * (j * nx + i) + 1] = Math.round(
        (10 * (sums[hi] - sums[lo])) / (hi - lo),
      );
    }
  }
  const depthMap = new T.DataTexture(sounding, nx, ny, T.RGFormat);
  depthMap.magFilter = depthMap.minFilter = T.LinearFilter;
  depthMap.needsUpdate = true;
  const box = (count, spacing) =>
    new T.Vector4(
      x0 - spacing / 2,
      y0 - spacing / 2,
      1 / (count[0] * spacing),
      1 / (count[1] * spacing),
    );
  const depthBox = box([nx, ny], step);

  // Roads, paving, sand and pools at one pixel per metre. Alpha marks made ground.
  const plan = document.createElement("canvas");
  plan.width = Math.round(width);
  plan.height = Math.round(length);
  const pen = plan.getContext("2d");
  pen.setTransform(1, 0, 0, -1, -(x0 - step / 2), y0 - step / 2 + length);
  function trace(flat, from = 0) {
    pen.beginPath();
    for (let k = from; k < flat.length; k += 2)
      pen.lineTo(flat[k], flat[k + 1]);
  }
  pen.lineJoin = pen.lineCap = "round";
  pen.fillStyle = "#e6d6b4";
  for (const sand of site.beach) {
    trace(sand);
    pen.fill();
  }
  pen.strokeStyle = "#cbb894";
  for (const path of site.paths) {
    pen.lineWidth = path[0];
    trace(path, 1);
    pen.stroke();
  }
  pen.strokeStyle = "#8d8f8c";
  for (const road of site.roads) {
    pen.lineWidth = road[0];
    trace(road, 1);
    pen.stroke();
  }
  pen.fillStyle = pen.strokeStyle = "#cfc6b4";
  pen.lineWidth = 5;
  for (const b of site.buildings) {
    trace(b, 1);
    pen.closePath();
    pen.fill();
    pen.stroke();
  }
  pen.fillStyle = "#3fc4d6";
  for (const pool of site.pools) {
    trace(pool);
    pen.fill();
  }
  const made = pen.getImageData(0, 0, plan.width, plan.height).data;
  const overlay = new T.CanvasTexture(plan);
  overlay.colorSpace = T.SRGBColorSpace;
  overlay.anisotropy = 4;

  const sun = new T.Vector3(-0.42, 0.72, 0.45).normalize();
  const uniforms = {
    image: { value: image },
    cover: { value: cover },
    overlay: { value: overlay },
    waves: { value: ripples },
    imageBox: { value: box([site.picture.width, site.picture.height], 5) },
    coverBox: { value: box([site.cover.nx, site.cover.ny], site.cover.step) },
    sun: { value: sun },
    clockS: { value: 0 },
    depthM: { value: depth },
    level: { value: 1 },
    immersed: { value: 0 },
    wet: { value: 1 },
    contours: { value: 0 },
    coverage: { value: 0 },
    showBed: { value: 1 },
    showLand: { value: 1 },
    span: { value: new T.Vector2(-35, 35) },
  };
  const ground = new T.Mesh(
    relief,
    new T.ShaderMaterial({
      uniforms,
      vertexShader: `
        attribute float fill;
        uniform float depthM, level;
        uniform vec2 span;
        varying vec3 world, slope;
        varying float survey, gap;
        void main(){
          vec3 p = position;
          survey = p.y;
          vec2 d = max(vec2(max(-15.-p.x, p.x-115.), max(span.x-p.z, p.z-span.y)), 0.);
          float pad = level*(1.-smoothstep(0.,40.,length(d)));
          p.y = mix(p.y, -depthM-.045, pad);
          world = p;
          slope = mix(normal, vec3(0.,1.,0.), pad);
          gap = fill;
          gl_Position = projectionMatrix*viewMatrix*vec4(p,1.);
        }`,
      fragmentShader: `
        uniform sampler2D image, cover, overlay, waves;
        uniform vec4 imageBox, coverBox;
        uniform vec3 sun;
        uniform float clockS, immersed, wet, contours, coverage, showBed, showLand;
        varying vec3 world, slope;
        varying float survey, gap;
        float hash(vec2 a){vec3 p=fract(a.xyx*vec3(.1031,.103,.0973));p+=dot(p,p.yzx+33.33);return fract((p.x+p.y)*p.z);}
        float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);}
        void main(){
          bool sea = survey < 0.;
          if ((sea ? showBed : showLand) < .5) discard;
          vec2 q = world.xz;
          vec2 local = vec2(world.x, -world.z);
          vec2 uv = (local - imageBox.xy)*imageBox.zw;
          bool mapped = all(greaterThan(uv, vec2(0.))) && all(lessThan(uv, vec2(1.)));
          float r = length(cameraPosition - world);
          float close = 1.-smoothstep(25.,140.,r);
          float n1 = noise(q*.07), n2 = noise(q*.45), n3 = noise(q*1.16), n4 = noise(q*4.1), n5 = noise(q*21.);
          // Drop the grain that would shimmer once a metre is smaller than a pixel.
          n4 = mix(.5, n4, close);
          n5 = mix(.5, n5, 1.-smoothstep(6.,40.,r));
          float fine = n2*.52+n3*.29+n4*.14+n5*.05;
          vec3 n = normalize(slope);
          vec3 color;
          if (sea) {
            float depth = -world.y;
            vec4 w = mapped ? texture2D(cover, (local - coverBox.xy)*coverBox.zw) : vec4(0.);
            float known = min(1., w.r+w.g+w.b+w.a);
            float ripple = sin(dot(q, vec2(7.4,2.6)) + 4.*n3)*close;
            vec3 sand = vec3(.80,.74,.60)*(.9+.14*n3+.04*ripple);
            vec3 turf = mix(vec3(.19,.21,.09), vec3(.44,.42,.21), fine);
            vec3 algae = mix(sand*.82, turf, smoothstep(.3,.62, n1*.35+n2*.4+n4*.25));
            float crack = abs(sin(fine*22.+q.x*2.+1.1*sin(q.y*3.)));
            vec3 rock = mix(vec3(.17,.14,.11), vec3(.55,.46,.34), fine)*(.72+.28*smoothstep(.05,.5,crack));
            vec3 hard = mix(vec3(.38,.35,.28), vec3(.63,.57,.45), n3);
            hard = mix(hard, vec3(.33,.17,.27), smoothstep(.66,.78,n4*.6+n5*.4)*.7);
            color = sand*w.r + algae*w.g + rock*w.b + hard*w.a + mix(rock,sand,.6)*(1.-known);
            float light = .42 + .7*max(dot(n,sun),0.);
            vec2 c = texture2D(waves,(q - vec2(.3,-.55)*world.y)*.087+vec2(.017,.032)*clockS).zw-.5;
            light *= 1. + wet*(1.1*c.x+.6*c.y)*exp(-.1*depth);
            color *= .82*light*mix(vec3(1.), exp(-vec3(.115,.032,.02)*depth), wet);
            if (contours > .5) {
              float d = -survey, w1 = fwidth(d), w5 = fwidth(d/5.);
              float minor = (1.-smoothstep(0.,1.5*w1,abs(fract(d+.5)-.5)))*(1.-smoothstep(.12,.4,w1));
              float major = 1.-smoothstep(0.,2.*w5,abs(fract(d/5.+.5)-.5));
              color = mix(color, vec3(.93,.99,1.), max(minor*.3, major*.62));
            }
            if (coverage > .5 && gap > .5)
              color = mix(color, vec3(1.,.47,.36), .2+.32*step(.5, fract((q.x+q.y)*.16)));
            vec3 deep = mix(vec3(.02,.3,.38), vec3(.004,.105,.16), smoothstep(5.,45.,r));
            color = mix(color, deep, immersed*(1.-exp(-.055*r)));
          } else {
            vec3 seen = mapped ? texture2D(image, uv).rgb : vec3(.012,.03,.009);
            seen = pow(seen, vec3(.8))*2.1;
            seen *= .8+.45*mix(n1, fine, close);
            vec4 built = mapped ? texture2D(overlay, uv) : vec4(0.);
            built.rgb *= .88+.24*n4;
            color = mix(seen, built.rgb, built.a);
            color = mix(color, vec3(.83,.77,.63)*(.9+.15*n3), (1.-smoothstep(.2,.75,world.y))*.85);
            color *= .5 + .78*max(dot(n,sun),0.);
            color = mix(color, vec3(.69,.86,.92), 1.-exp(-.00026*r));
          }
          gl_FragColor = vec4(color,1.);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }`,
    }),
  );
  ground.name = "Surveyed relief";
  ground.frustumCulled = false;
  root.add(ground);

  // Flat-shaded prisms from the mapped footprints. Heights are tagged or typical.
  const town = group("Buildings");
  {
    const points = [],
      tints = [];
    const walls = [0xf2ede2, 0xe8dcc8, 0xf6f1ea, 0xe3d3bd, 0xdccbb5];
    const roofs = [0xd8d2c8, 0xc9c2b6, 0xb9674a, 0xe6e1d8, 0xa8a39a];
    const tint = new T.Color();
    function corner(x, y, z, hex) {
      points.push(x, z, -y);
      tint.setHex(hex);
      tints.push(tint.r, tint.g, tint.b);
    }
    site.buildings.forEach((b, id) => {
      const outline = [];
      for (let k = 1; k < b.length; k += 2)
        outline.push(new T.Vector2(b[k], b[k + 1]));
      if (outline.length < 3) return;
      const floors = outline.map((p) => surveyed(p.x, p.y));
      const base = Math.min(...floors) - 0.4,
        top = Math.max(...floors) + b[0];
      const wall = walls[id % walls.length],
        roof = roofs[(id * 7) % roofs.length];
      outline.forEach((a, k) => {
        const c = outline[(k + 1) % outline.length];
        corner(a.x, a.y, base, wall);
        corner(c.x, c.y, base, wall);
        corner(c.x, c.y, top, wall);
        corner(a.x, a.y, base, wall);
        corner(c.x, c.y, top, wall);
        corner(a.x, a.y, top, wall);
      });
      for (const face of T.ShapeUtils.triangulateShape(outline, []))
        for (const k of face) corner(outline[k].x, outline[k].y, top, roof);
    });
    const geometry = new T.BufferGeometry();
    geometry.setAttribute("position", new T.Float32BufferAttribute(points, 3));
    geometry.setAttribute("color", new T.Float32BufferAttribute(tints, 3));
    const mesh = new T.Mesh(
      geometry,
      distant(
        new T.MeshStandardMaterial({
          vertexColors: true,
          flatShading: true,
          roughness: 0.92,
          side: T.DoubleSide,
        }),
      ),
    );
    mesh.frustumCulled = false;
    town.add(mesh);
  }

  // Indicative canopy wherever the satellite image is green and nothing is mapped.
  const canopy = group("Vegetation");
  {
    const sample = document.createElement("canvas");
    sample.width = site.picture.width;
    sample.height = site.picture.height;
    const view = sample.getContext("2d", { willReadFrequently: true });
    view.drawImage(site.picture, 0, 0);
    const seen = view.getImageData(0, 0, sample.width, sample.height).data;
    let seed = 7;
    const random = () => {
      seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
      return seed / 4294967296;
    };
    function pixel(x, y) {
      const u = Math.floor((x - x0 + step / 2) / 5),
        v = sample.height - 1 - Math.floor((y - y0 + step / 2) / 5);
      const k =
        4 *
        (clamp(v, 0, sample.height - 1) * sample.width +
          clamp(u, 0, sample.width - 1));
      return [seen[k] / 255, seen[k + 1] / 255, seen[k + 2] / 255];
    }
    function paved(x, y) {
      const u = Math.floor(x - x0 + step / 2),
        v = plan.height - 1 - Math.floor(y - y0 + step / 2);
      return (
        made[
          4 *
            (clamp(v, 0, plan.height - 1) * plan.width +
              clamp(u, 0, plan.width - 1)) +
            3
        ] > 40
      );
    }
    const spacing = matchMedia("(pointer:coarse)").matches ? 14 : 9.5;
    const trees = [],
      palms = [];
    for (let y = y0 + 6; y < y0 + length - 6; y += spacing)
      for (let x = x0 + 6; x < x0 + width - 6; x += spacing) {
        const px = x + (random() - 0.5) * spacing,
          py = y + (random() - 0.5) * spacing;
        const pick = random();
        if (nearest(kind, px, py) !== LAND || paved(px, py)) continue;
        const [r, g, b] = pixel(px, py);
        const floor = surveyed(px, py);
        if (floor < 0.45) continue;
        if (g > r * 1.08 && g > b * 1.05 && r + g + b < 0.9)
          trees.push([px, py, floor, r, g, b]);
        else if (pick < 0.3 && r + g + b < 1.9) palms.push([px, py, floor]);
      }
    const blob = new T.IcosahedronGeometry(1, 0);
    blob.setAttribute("normal", blob.getAttribute("position"));
    const leaves = new T.InstancedMesh(
      blob,
      distant(new T.MeshStandardMaterial({ roughness: 1 })),
      trees.length,
    );
    const matrix = new T.Matrix4(),
      turn = new T.Quaternion(),
      at = new T.Vector3(),
      size = new T.Vector3(),
      tint = new T.Color(),
      up = new T.Vector3(0, 1, 0);
    trees.forEach(([x, y, floor, r, g, b], k) => {
      const spread = 3.4 + 2.6 * random(),
        tall = 5.5 + 5 * random();
      turn.setFromAxisAngle(up, random() * 6.283);
      matrix.compose(
        at.set(x, floor + tall * 0.52, -y),
        turn,
        size.set(spread, tall * 0.5, spread * (0.8 + 0.4 * random())),
      );
      leaves.setMatrixAt(k, matrix);
      const shade = 0.75 + 0.55 * random();
      leaves.setColorAt(
        k,
        tint.setRGB(r * shade, g * shade, b * shade, T.SRGBColorSpace),
      );
    });
    leaves.frustumCulled = false;
    canopy.add(leaves);

    // A leaning trunk and seven drooping fronds.
    const parts = [],
      shades = [];
    function add(geometry, hex) {
      const flat = geometry.index ? geometry.toNonIndexed() : geometry;
      parts.push(...flat.getAttribute("position").array);
      tint.setHex(hex);
      for (let k = 0; k < flat.getAttribute("position").count; k++)
        shades.push(tint.r, tint.g, tint.b);
    }
    const trunk = new T.CylinderGeometry(0.1, 0.17, 6.4, 5, 1, true);
    trunk.translate(0, 3.2, 0);
    add(trunk, 0x8d7a5e);
    for (let k = 0; k < 7; k++) {
      const frond = new T.PlaneGeometry(0.85, 3.3, 1, 4);
      frond.translate(0, 1.65, 0);
      const p = frond.getAttribute("position");
      for (let v = 0; v < p.count; v++) {
        const along = p.getY(v);
        p.setXYZ(
          v,
          p.getX(v) * (1 - along / 4.2),
          0.42 * along - 0.14 * along * along,
          along,
        );
      }
      frond.rotateY((k / 7) * 6.283 + 0.3);
      frond.translate(0, 6.3, 0);
      add(frond, k % 2 ? 0x4f7a34 : 0x3d6a2c);
    }
    const palm = new T.BufferGeometry();
    palm.setAttribute("position", new T.Float32BufferAttribute(parts, 3));
    palm.setAttribute("color", new T.Float32BufferAttribute(shades, 3));
    palm.computeVertexNormals();
    const grove = new T.InstancedMesh(
      palm,
      distant(
        new T.MeshStandardMaterial({
          vertexColors: true,
          roughness: 0.9,
          side: T.DoubleSide,
        }),
      ),
      palms.length,
    );
    const lean = new T.Quaternion(),
      axis = new T.Vector3();
    palms.forEach(([x, y, floor], k) => {
      const tall = 0.75 + 0.6 * random();
      turn.setFromAxisAngle(up, random() * 6.283);
      lean.setFromAxisAngle(axis.set(1, 0, 0), 0.16 * random());
      matrix.compose(
        at.set(x, floor - 0.1, -y),
        turn.multiply(lean),
        size.set(tall, tall, tall),
      );
      grove.setMatrixAt(k, matrix);
    });
    grove.frustumCulled = false;
    canopy.add(grove);
  }

  // The April surface positions and drawn alignments. Only 100 m of the main line is simulated.
  const route = group("Mapped barrier route");
  {
    const shades = { main: 0xff6a1f, extension: 0xffb347, auxiliary: 0xcfe2e8 };
    const floats = { main: [], extension: [] };
    // The simulated screen stands in for the mapped line along its own 100 m.
    const modelled = (p) => p.x > -1 && p.x < 101 && Math.abs(p.z) < 4;
    for (const { role, xy } of site.routes) {
      const line = [];
      for (let k = 0; k < xy.length; k += 2)
        line.push(new T.Vector3(xy[k], 0.3, -xy[k + 1]));
      const pieces = [];
      for (let k = 1; k < line.length; k++) {
        const span = line[k].distanceTo(line[k - 1]);
        for (let d = 0; d < span; d += 1) {
          const a = line[k - 1].clone().lerp(line[k], d / span),
            b = line[k - 1].clone().lerp(line[k], Math.min(1, (d + 1) / span));
          if (role === "auxiliary" || !(modelled(a) && modelled(b)))
            pieces.push(a, b);
        }
      }
      const drawn = new T.LineSegments(
        new T.BufferGeometry().setFromPoints(pieces),
        new T.LineBasicMaterial({
          color: shades[role],
          transparent: role === "auxiliary",
          opacity: role === "auxiliary" ? 0.55 : 1,
          fog: false,
        }),
      );
      drawn.frustumCulled = false;
      drawn.userData.role = role;
      route.add(drawn);
      if (role === "auxiliary") continue;
      for (let k = 1; k < line.length; k++) {
        const span = line[k].distanceTo(line[k - 1]);
        for (let d = 0.5; d < span; d += 1) {
          const p = line[k - 1].clone().lerp(line[k], d / span);
          if (!modelled(p)) floats[role].push(p);
        }
      }
    }
    const matrix = new T.Matrix4();
    for (const [role, places] of Object.entries(floats)) {
      const beads = new T.InstancedMesh(
        new T.SphereGeometry(0.19, 8, 6),
        new T.MeshStandardMaterial({ color: 0xf2600f, roughness: 0.6 }),
        places.length,
      );
      places.forEach((p, k) =>
        beads.setMatrixAt(k, matrix.setPosition(p.x, 0.12, p.z)),
      );
      beads.frustumCulled = false;
      beads.userData.role = role;
      route.add(beads);
    }
    const marks = new T.InstancedMesh(
      new T.SphereGeometry(0.3, 10, 8),
      new T.MeshStandardMaterial({ color: 0xfff6e8, roughness: 0.5 }),
      site.fixes.length,
    );
    site.fixes.forEach(([, , x, y], k) =>
      marks.setMatrixAt(k, matrix.setPosition(x, 0.14, -y)),
    );
    marks.frustumCulled = false;
    route.add(marks);
  }

  // Independent depth observations at their own recorded heights.
  const checks = group("Soundings");
  {
    const points = [],
      tints = [];
    for (const [values, shade] of [
      [site.echo, [1, 1, 1]],
      [site.laser, [1, 0.8, 0.25]],
    ])
      for (let k = 0; k < values.length; k += 3) {
        points.push(values[k], values[k + 2], -values[k + 1]);
        tints.push(...shade);
      }
    const geometry = new T.BufferGeometry();
    geometry.setAttribute("position", new T.Float32BufferAttribute(points, 3));
    geometry.setAttribute("color", new T.Float32BufferAttribute(tints, 3));
    const dots = new T.Points(
      geometry,
      new T.PointsMaterial({
        size: 4,
        sizeAttenuation: false,
        vertexColors: true,
        fog: false,
        toneMapped: false,
      }),
    );
    dots.frustumCulled = false;
    checks.add(dots);
  }

  const pin = new T.Mesh(
    new T.TorusGeometry(1, 0.09, 8, 40),
    new T.MeshBasicMaterial({
      color: 0xffc475,
      fog: false,
      toneMapped: false,
      transparent: true,
      depthTest: false,
    }),
  );
  pin.rotation.x = Math.PI / 2;
  pin.visible = false;
  pin.renderOrder = 3;
  root.add(pin);
  scene.add(root);

  // March a view ray to the drawn ground, then bisect the crossing.
  function probe(ray) {
    const p = new T.Vector3();
    const above = (t) => {
      ray.at(t, p);
      return p.y - shown(p.x, -p.z);
    };
    if (above(0) < 0) return null;
    let last = 0;
    for (let t = 0.2; t < 6000; t += Math.max(0.3, t * 0.015)) {
      if (above(t) < 0) {
        let lo = last,
          hi = t;
        for (let k = 0; k < 24; k++) {
          const mid = (lo + hi) / 2;
          if (above(mid) < 0) hi = mid;
          else lo = mid;
        }
        ray.at(hi, p);
        return inside(p.x, -p.z) ? p : null;
      }
      last = t;
    }
    return null;
  }

  function least(x, y) {
    const [i, j, u, v] = cell(x, y);
    const k = 2 * (j * nx + i) + 1,
      row = 2 * nx;
    return (
      ((sounding[k] * (1 - u) + sounding[k + 2] * u) * (1 - v) +
        (sounding[k + row] * (1 - u) + sounding[k + row + 2] * u) * v) /
      10
    );
  }
  function nearFix(x, y) {
    const fix = site.fixes.find((f) => Math.hypot(f[2] - x, f[3] - y) < 5);
    return fix ? fix[0] : null;
  }

  return {
    nearFix,
    least,
    depthMap,
    depthBox,
    surveyed,
    shown,
    describe,
    probe,
    pin,
    places: site.places,
    north: (() => {
      const b = (site.frame.grid_bearing_deg * Math.PI) / 180;
      return new T.Vector3(Math.cos(b), 0, -Math.sin(b));
    })(),
    update({ t, depthM, levelled, reach, immersed, wet, hidden, whole }) {
      depth = depthM;
      span = [reach[0] - 13, reach[1] + 13];
      uniforms.span.value.set(...span);
      level = levelled ? 1 : 0;
      uniforms.clockS.value = t;
      uniforms.depthM.value = depthM;
      uniforms.level.value = level;
      uniforms.immersed.value = immersed;
      uniforms.wet.value = wet;
      uniforms.showBed.value = +!hidden.has("bed");
      uniforms.showLand.value = +!hidden.has("land");
      uniforms.contours.value = +!hidden.has("contours");
      uniforms.coverage.value = +!hidden.has("coverage");
      ground.visible = !(hidden.has("bed") && hidden.has("land"));
      town.visible = canopy.visible = !hidden.has("land");
      route.visible = !hidden.has("route");
      // A whole-route run draws its own moving screen in place of the mapped main line.
      for (const part of route.children)
        if (part.userData.role === "main") part.visible = !whole;
      checks.visible = !hidden.has("soundings");
    },
  };
}
