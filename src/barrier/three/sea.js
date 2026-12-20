/* global THREE, scene, camera, run, anchor, view, field, scenery */

// A seamless spectrum of capillary slopes (RG) and two wider patterns (BA).
// Sampling this texture only changes the lighting, never the wave elevations.
function rippleMap() {
  const size = 256;
  if (!rippleMap.pixels) {
    let seed = 42;
    function random() {
      seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
      return seed / 4294967296;
    }
    const sums = new Float32Array(size * size * 4);
    const sine = Float32Array.from({ length: size }, (_, i) =>
      Math.sin((i * Math.PI * 2) / size),
    );
    for (let band = 0; band < 6; band++) {
      for (let j = 0; j < 12; j++) {
        const a = random() * Math.PI;
        const k = 2 ** band * (1 + random());
        const dx = Math.round(k * Math.cos(a));
        const dy = Math.round(k * Math.sin(a));
        const phi = Math.floor(random() * size);
        const wind = (0.6 + 0.4 * Math.sin(a)) / k;
        const wide = 1 / Math.sqrt(k);
        let p = 0;
        for (let y = 0; y < size; y++) {
          let phase = phi + y * dy;
          for (let x = 0; x < size; x++, phase += dx) {
            const s = sine[phase & 255];
            sums[p++] += s * dx * wind;
            sums[p++] += s * dy * wind;
            sums[p++] += sine[(phase + 64) & 255] * wide;
            sums[p++] += s * wide;
          }
        }
      }
    }
    rippleMap.pixels = Uint8ClampedArray.from(sums, (x) => 127.5 + 14 * x);
  }
  const map = new THREE.DataTexture(
    new Uint8Array(rippleMap.pixels.buffer),
    size,
    size,
  );
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.minFilter = THREE.LinearMipmapLinearFilter;
  map.magFilter = THREE.LinearFilter;
  map.generateMipmaps = true;
  map.needsUpdate = true;
  return map;
}

// Depth-tested scattering behind the nearest fittings, with a denser layer
// at the horizon. The two slices share one draw call and the water texture.
function seaHaze(uniforms) {
  const T = THREE;
  const geometry = new T.BufferGeometry();
  const points = [];
  for (const z of [1, 0]) {
    for (const [x, y] of [
      [-1, -1],
      [1, -1],
      [1, 1],
      [-1, 1],
    ])
      points.push(x, y, z);
  }
  geometry.setAttribute("position", new T.Float32BufferAttribute(points, 3));
  geometry.setIndex([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7]);
  const material = new T.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    toneMapped: false,
    vertexShader: `
      uniform vec3 pivot;
      varying vec3 world;
      varying float horizon;
      void main(){
        vec3 ray = vec3(position.x/projectionMatrix[0][0],position.y/projectionMatrix[1][1],-1.);
        horizon = position.z;
        float d = max(5.4, length(cameraPosition-pivot)+2.) + 35.*horizon;
        world = cameraPosition + (ray * mat3(viewMatrix))*d;
        gl_Position = projectionMatrix * vec4(ray * d,1.);
      }
    `,
    fragmentShader: `
      uniform sampler2D waves;
      uniform float clockS, immersed, depthM;
      varying vec3 world;
      varying float horizon;
      void main() {
        vec2 light = world.xz - vec2(.3,-.55)*world.y;
        vec2 caustic = texture2D(waves,light*.087+vec2(.017,.032)*clockS).zw-.5;
        float lit = clamp(.89+world.y*.11+.98*caustic.x+.52*caustic.y,0.,1.);
        vec3 fog = mix(vec3(.002,.13,.26),vec3(.027,.65,.71),lit);
        fog = mix(fog,vec3(.004,.265,.36),.75*horizon);
        float water = (1.-smoothstep(-.65,1.8,world.y))*immersed;
        water *= smoothstep(0.,min(3.,.55*depthM),world.y+depthM);
        gl_FragColor = vec4(fog,water*mix(.32,.995,horizon));
      }
    `,
  });
  const haze = new T.Mesh(geometry, material);
  haze.name = "Underwater light";
  haze.renderOrder = -4;
  haze.frustumCulled = false;
  return haze;
}

// Still water to the horizon, with a 5 m grid across the bay for the swell.
function farSea() {
  if (farSea.geometry) return farSea.geometry;
  const T = THREE;
  const cell = 5,
    cols = 401,
    rows = 361,
    skirt = 9000;
  const points = new Float32Array(cols * rows * 3);
  for (let j = 0; j < rows; j++)
    for (let i = 0; i < cols; i++) {
      const x = 50 + (i - (cols - 1) / 2) * cell,
        y = (j - (rows - 1) / 2) * cell;
      points.set(
        [
          x + (i === 0 ? -skirt : i === cols - 1 ? skirt : 0),
          0,
          -y - (j === 0 ? -skirt : j === rows - 1 ? skirt : 0),
        ],
        3 * (j * cols + i),
      );
    }
  const faces = new Uint32Array((cols - 1) * (rows - 1) * 6);
  for (let j = 0, f = 0; j < rows - 1; j++)
    for (let i = 0; i < cols - 1; i++, f += 6) {
      const a = j * cols + i,
        b = a + cols;
      faces.set([a, a + 1, b, b, a + 1, b + 1], f);
    }
  farSea.geometry = new T.BufferGeometry();
  farSea.geometry.setAttribute("position", new T.BufferAttribute(points, 3));
  farSea.geometry.setIndex(new T.BufferAttribute(faces, 1));
  return farSea.geometry;
}

function ocean() {
  const T = THREE;
  const texture = rippleMap();
  const regular = !run.wave.components;
  // One wave train stands in for the sea state outside the saved field.
  let swell = [
    run.wave.amplitude_m || 0,
    run.wave.k_rad_m || 0,
    run.wave.omega_rad_s || 0,
  ];
  if (!regular) {
    let energy = 0,
      number = 0,
      rate = 0;
    for (const [a, , ky, omega] of run.wave.components) {
      energy += a * a;
      number += a * a * ky;
      rate += a * a * omega;
    }
    swell = [Math.sqrt(energy), number / energy, rate / energy];
  }
  const uniforms = {
    waves: { value: texture },
    through: { value: null },
    size: { value: new T.Vector2() },
    pivot: { value: new T.Vector3() },
    clockS: { value: 0 },
    cutaway: { value: false },
    depthM: { value: run.depth_m },
    immersed: { value: 0 },
    bedMap: { value: scenery.depthMap },
    bedBox: { value: scenery.depthBox },
    swell: { value: new T.Vector3(...swell) },
    hole: { value: new T.Vector4() },
  };
  const shader = {
    uniforms,
    side: T.DoubleSide,
    forceSinglePass: true,
    transparent: true,
    depthWrite: true,
    toneMapped: false,
    vertexShader: `
      varying vec3 world;
      varying vec3 waveNormal;
      #ifdef FAR
      uniform sampler2D bedMap;
      uniform vec4 bedBox;
      uniform vec3 swell;
      uniform float clockS;
      #endif
      void main() {
        world = position;
        #ifdef FAR
        // Height stays below the breaking limit of the shallowest water crossed.
        float least = texture2D(bedMap, (vec2(world.x,-world.z)-bedBox.xy)*bedBox.zw).g*25.5;
        float limit = min(1., .39*least/max(swell.x,.001));
        limit *= 1.-smoothstep(700.,950.,max(abs(world.x-50.),abs(world.z)));
        float phase = -swell.y*world.z - swell.z*clockS;
        world.y = swell.x*limit*cos(phase);
        waveNormal = normalize(vec3(0.,1.,-swell.x*limit*swell.y*sin(phase)));
        #else
        waveNormal = normal;
        #endif
        gl_Position = projectionMatrix * viewMatrix * vec4(world, 1.);
      }
    `,
    fragmentShader: `
      uniform sampler2D waves, through, bedMap;
      uniform vec2 size;
      uniform vec4 bedBox, hole;
      uniform vec3 pivot, swell;
      uniform float clockS;
      uniform bool cutaway;
      varying vec3 world;
      varying vec3 waveNormal;
      const mat2 turn = mat2(.8, .6, -.6, .8);
      float square(float v) {return v*v;}
      float sat(float v) {return clamp(v, 0., 1.);}

      void main() {
        #ifdef FAR
        if (world.x > hole.x && world.x < hole.y && -world.z > hole.z && -world.z < hole.w) discard;
        #endif
        vec2 axis = cameraPosition.xz - pivot.xz;
        axis /= max(length(axis), .0001);
        float edge = dot(world.xz - pivot.xz, axis) + .68;
        if (cutaway && edge > 0.) discard;

        vec3 eye = cameraPosition - world;
        float dist = length(eye);
        vec3 v = eye / dist;
        vec2 p = world.xz;
        float t = clockS;
        vec4 a = texture2D(waves, p*.156 + vec2(.018,.056)*t) - .5;
        vec4 b = texture2D(waves, turn*p*.44 + vec2(-.081,.097)*t) - .5;
        vec4 c = texture2D(waves, p.yx*1.82 + vec2(.19,-.046)*t) - .5;
        vec2 slope = a.xy*.235 + (b.xy*turn)*.22 + c.yx*.215;
        vec3 n = normalize(normalize(waveNormal) + vec3(slope.x,0.,slope.y));
        float facing = sat(abs(dot(n,v)));
        float fresnel = .021 + .979*pow(1.-facing,5.);
        vec3 r = reflect(-v, n);
        vec2 uv = gl_FragCoord.xy / size;

        // A single display-colour copy retains the net and all the moving fittings.
        // Offset vanishes at screen edges and near the cut to avoid sampling outside.
        vec2 border = min(uv,1.-uv);
        float guard = smoothstep(0.,.04,min(border.x,border.y));
        if (cutaway) guard *= smoothstep(0., .14, -edge);
        vec3 normalView = mat3(viewMatrix)*n;
        vec2 bend = (mat3(viewMatrix)*vec3(slope.x,0.,slope.y)).xy;
        vec2 offset = (.036*bend + .0035*normalView.xy)*vec2(size.y/size.x,1.);
        vec3 source = texture2D(through, uv + offset*guard*min(1., 10./dist)).rgb;
        vec3 color;
        if (gl_FrontFacing) {
          vec3 ray = refract(-v,n,.7502);
          // Surveyed depth, and the shallowest water a wave has already crossed.
          vec2 bedDepth = texture2D(bedMap, (vec2(world.x,-world.z)-bedBox.xy)*bedBox.zw).rg*25.5;
          float column = max(.05, bedDepth.x + world.y);
          float path = column / max(.4,-ray.y);
          vec2 bed = p + ray.xz*path;
          vec4 sand = texture2D(waves, bed*.035);
          float shoal = sat(.53 + 1.32*(sand.z-.5) + .74*(sand.w-.5) + .44*a.w + .18*b.z);
          vec3 lagoon = mix(vec3(.002,.18,.23),vec3(.01,.72,.69),shoal);
          lagoon = mix(lagoon,vec3(.006,.30,.41),smoothstep(7.,32.,dist)*.53);
          lagoon = mix(lagoon,vec3(.004,.105,.27),smoothstep(7.5,22.,bedDepth.x));
          vec3 visibility = exp(-vec3(.123,.109,.096)*path);
          color = mix(lagoon, source, visibility);
          vec2 sky = r.xz / (.2 + abs(r.y));
          float haze = pow(1.-sat(r.y), 3.);
          float cloud = smoothstep(.54,.86, texture2D(waves,sky*.195).z);
          vec3 reflected = mix(vec3(.11,.50,.71),vec3(.87,.965,.985),sat(haze + cloud*.54));
          float light = sat(dot(r,normalize(vec3(.29,.74,-.59))));
          float glint = pow(light,1850.)*.86 + pow(light,115.)*.17;
          reflected += vec3(1.,.98,.92)*pow(light,20.)*.28;
          float reflection = min(.9,fresnel + cloud*.09);
          color = sqrt(mix(color*color,reflected*reflected,reflection));
          color += vec3(1.,.98,.89)*glint;
          // Illustrative whitewater at the shoreline and where the swell first meets shoal water.
          float lace = smoothstep(.38,.62, b.z+.5+.5*c.w);
          float wash = 1.-smoothstep(0.,.5,column+.1*sin(.9*t+6.*a.z));
          // Whitewater where the limit is falling fastest, strongest on the crests.
          vec2 seaward = (vec2(world.x,-world.z-10.)-bedBox.xy)*bedBox.zw;
          float shoaling = (texture2D(bedMap,seaward).g*25.5-bedDepth.y)/10.;
          float breaking = (1.-smoothstep(.7,1.1,.39*bedDepth.y/max(swell.x,.001)))*smoothstep(.012,.07,shoaling);
          float crest = breaking*smoothstep(.2,.95,cos(-swell.y*world.z-swell.z*t+.5+2.*a.z))*step(.05,swell.x);
          color = mix(color,vec3(.93,.97,.96),max(wash*(.3+.7*lace),.85*crest*(.15+.85*lace)));
          float mist = smoothstep(300.,4500.,dist)*(1.-smoothstep(.22,.85,v.y));
          color = mix(color,vec3(.66,.83,.88),.9*mist);
        } else {
          // Refraction through Snell's window gives way to internal reflection.
          float window = smoothstep(.622,.693,facing);
          float gleam = .53 + .78*a.z + .48*b.w;
          vec3 mirror = mix(vec3(.002,.11,.185),vec3(.02,.53,.59),gleam);
          vec3 sky = mix(vec3(.1,.64,.76),vec3(.78,.98,.98),facing*facing);
          float nearRig = 1.-smoothstep(1.1,5.,distance(world.xz,pivot.xz));
          color = mix(mirror, mix(sky,source,.8), max(nearRig*.78, window));
          float caustic = smoothstep(.07,.29,a.w+.58*b.z+.21*c.y);
          color += vec3(.035,.104,.11)*caustic*smoothstep(.09,.68,facing);
          color += vec3(.11,.22,.22)*exp(-360.*square(facing-.66));
          color = mix(color,vec3(.004,.285,.37),smoothstep(4.,18.,dist));
          color = mix(color,source,smoothstep(18.,78.,dist));
        }
        if (cutaway) color += vec3(.24,.54,.46)*(1.-smoothstep(0.,max(.003,1.6*fwidth(edge)),-edge));
        gl_FragColor = vec4(color,1.);
      }
    `,
  };
  const mat = new T.ShaderMaterial(shader);
  const geom = new T.BufferGeometry();
  const mesh = new T.Mesh(geom, mat);
  mesh.name = "Wave surface";
  mesh.frustumCulled = false;
  mesh.renderOrder = 1;
  const haze = seaHaze(uniforms);
  scene.add(mesh, haze);
  mesh.onBeforeRender = (renderer) => {
    const size = renderer.getDrawingBufferSize(uniforms.size.value);
    let source = uniforms.through.value;
    if (
      !source ||
      source.image.width !== size.x ||
      source.image.height !== size.y
    ) {
      source?.dispose();
      source = new T.FramebufferTexture(size.x, size.y);
      source.magFilter = source.minFilter = T.LinearFilter;
      uniforms.through.value = source;
    }
    renderer.copyFramebufferToTexture(source);
  };

  const wide = view === "reach" || view === "bay";
  const reach = 205,
    rim = 150;
  function axis(center, span, steps) {
    const values = [];
    for (let i = -steps; i <= steps; i++) {
      const r = i / steps;
      values.push(center + span * r + (reach - span) * r ** 5);
    }
    return values;
  }
  const middle = wide ? 50 : anchor.x;
  // Crests of a regular wave run along the reach, so four columns carry it.
  const xs = regular
    ? [-reach, -rim, rim, reach].map((x) => middle + x)
    : axis(middle, wide ? 58 : 7, wide ? 52 : 27);
  const ys = axis(
    wide ? 0 : -anchor.z,
    wide ? 36 : 8,
    regular ? 100 : wide ? 36 : 31,
  );
  const width = xs.length;
  const height = ys.length;
  const position = new T.BufferAttribute(
    new Float32Array(width * height * 3),
    3,
  ).setUsage(T.DynamicDrawUsage);
  const faces = [];
  for (let j = 0; j < height; j++)
    for (let i = 0; i < width; i++) {
      const a = j * width + i,
        b = a + width;
      position.setXYZ(a, xs[i], 0, -ys[j]);
      if (i + 1 < width && j + 1 < height)
        faces.push(a, a + 1, b, b, a + 1, b + 1);
    }
  geom.setAttribute("position", position);
  geom.setIndex(faces);
  const compute = field(run.wave, xs, ys);
  const heights = new Float32Array(width * height);
  // The saved wave field gives way to the swell between the rim and the edge.
  const settle = (values) => {
    const centre = (values[0] + values.at(-1)) / 2;
    return values.map(
      (v) =>
        1 - T.MathUtils.smoothstep(Math.abs(v - centre), rim, reach - 1e-6),
    );
  };
  const calmX = settle(xs),
    calmY = settle(ys);
  const limit = (x, y) =>
    swell[0] ? Math.min(1, (0.39 * scenery.least(x, y)) / swell[0]) : 0;
  const outside = new T.ShaderMaterial({ ...shader, defines: { FAR: 1 } });
  const beyond = new T.Mesh(farSea(), outside);
  beyond.name = "Swell";
  beyond.frustumCulled = false;
  beyond.renderOrder = 2;
  scene.add(beyond);
  let last = null;
  function sample() {
    const t = uniforms.clockS.value;
    if (last === t) return;
    // Centre a regular-wave row on the tracked post to avoid interpolation at the measurement point.
    if (regular && !wide) {
      const shift = -anchor.z - ys[(height - 1) / 2];
      for (let j = 0; j < height; j++) ys[j] += shift;
    }
    // Overlap the two meshes slightly so their different spacing leaves no crack.
    uniforms.hole.value.set(xs[0] + 3, xs.at(-1) - 3, ys[0] + 3, ys.at(-1) - 3);
    compute(t, heights);
    for (let i = 0; i < heights.length; i++) {
      const y = ys[Math.floor(i / width)];
      const saved = calmX[i % width] * calmY[Math.floor(i / width)];
      if (saved < 1)
        heights[i] =
          saved * heights[i] +
          (1 - saved) *
            swell[0] *
            limit(xs[i % width], y) *
            Math.cos(swell[1] * y - swell[2] * t);
      position.setY(i, heights[i]);
      if (regular && !wide) position.setZ(i, -ys[Math.floor(i / width)]);
    }
    position.needsUpdate = true;
    geom.computeVertexNormals();
    last = t;
  }
  function bin(values, x) {
    let lo = 0,
      hi = values.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (values[mid] <= x) lo = mid;
      else hi = mid;
    }
    return lo;
  }
  function elevation(x, y) {
    sample();
    const i = bin(xs, x),
      j = bin(ys, y);
    const u = T.MathUtils.clamp((x - xs[i]) / (xs[i + 1] - xs[i]), 0, 1);
    const v = T.MathUtils.clamp((y - ys[j]) / (ys[j + 1] - ys[j]), 0, 1);
    const k = j * width + i;
    const h = heights;
    return u + v <= 1
      ? h[k] * (1 - u - v) + h[k + 1] * u + h[k + width] * v
      : h[k + width + 1] * (u + v - 1) +
          h[k + width] * (1 - u) +
          h[k + 1] * (1 - v);
  }
  return {
    update(t, mode, center) {
      uniforms.clockS.value = t;
      uniforms.pivot.value.copy(center);
      uniforms.cutaway.value = mode === 0;
      mesh.visible = beyond.visible = mode !== 2;
      haze.visible = false;
      uniforms.immersed.value = 0;
      if (!mesh.visible) return;
      const c = camera.position;
      const depth = elevation(c.x, -c.z) - c.y;
      uniforms.immersed.value =
        mode === 0 ? 1 : T.MathUtils.smoothstep(depth, 0, 0.15);
      haze.visible = mode === 0 || depth > 0;
    },
    elevation,
    immersed: () => uniforms.immersed.value,
    dispose() {
      scene.remove(mesh, haze, beyond);
      outside.dispose();
      haze.geometry.dispose();
      haze.material.dispose();
      uniforms.through.value?.dispose();
      geom.dispose();
      mat.dispose();
      texture.dispose();
    },
  };
}
