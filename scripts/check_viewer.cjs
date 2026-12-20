// Exercise the distributed page and WebGL controls with real browser input.
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const { chromium } = require(
  process.env.PLAYWRIGHT_DRIVER || "playwright-core",
);

const url =
  pathToFileURL("reports/three.html").href +
  "?case=case1&frame=89&view=surface&leg=O3&drag=pan";
const pan = "button[data-drag=pan]";
const orbit = "button[data-drag=orbit]";
const delta = (a, b) => a.map((x, i) => x - b[i]);
const norm = (v) => Math.hypot(...v);

async function open(page, link = url) {
  await page.goto(link);
  await page.waitForFunction(
    () =>
      document.getElementById("loading").hidden ||
      !document.querySelector("#loading a").hidden,
  );
  assert(
    await page.locator("#loading").isHidden(),
    await page.innerText("#loading"),
  );
}

async function pose(page) {
  return page.evaluate(() => ({
    eye: camera.position.toArray(),
    target: controls.target.toArray(),
    frame: document.getElementById("time").value,
    link: viewLink(),
  }));
}

function translated(a, b) {
  const move = delta(b.eye, a.eye);
  assert(norm(move) > 0.01, "The drag did not move the camera");
  assert(
    norm(delta(move, delta(b.target, a.target))) < 1e-6,
    "Panning rotated or zoomed the camera",
  );
  assert.equal(b.frame, a.frame, "Panning changed the selected sample");
}

async function desktop(page) {
  await open(page);
  const start = await pose(page);
  const r = await page.locator("#viewport").boundingBox();
  const drag = async () => {
    const x = r.x + r.width / 2,
      y = r.y + r.height / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 60, y + 30, { steps: 2 });
    await page.mouse.up();
  };
  await drag();
  const moved = await pose(page);
  translated(start, moved);
  await open(page, moved.link);
  const shared = await pose(page);
  assert(norm(delta(shared.eye, moved.eye)) < 1e-5);
  assert(norm(delta(shared.target, moved.target)) < 1e-5);
  assert.equal(await page.getAttribute(pan, "aria-pressed"), "true");
  await page.keyboard.press("Shift+ArrowLeft");
  translated(shared, await pose(page));
  await page.click("#zoom-in");
  const close = await pose(page);
  assert(
    norm(delta(close.eye, close.target)) < norm(delta(start.eye, start.target)),
  );
  await page.click("#reset");
  assert(norm(delta(start.eye, (await pose(page)).eye)) < 1e-6);
  await page.click(orbit);
  await drag();
  const turned = await pose(page);
  assert(norm(delta(start.eye, turned.eye)) > 0.1);
  assert(norm(delta(start.target, turned.target)) < 1e-6);

  await page.click("#layers");
  await page.check("#solo");
  await page.uncheck("[data-part=buoys]");
  await page.click("#close-layers");
  const stripped = await pose(page);
  await open(page, stripped.link);
  assert(await page.isChecked("#solo"));
  assert(!(await page.isChecked("[data-part=buoys]")));
  assert(await page.isChecked("[data-part=hardware]"));
  console.log(
    "Verified Pan, Orbit, Zoom, Recenter, keyboard, layers and shared camera.",
  );
}

async function bay(page) {
  await page.click('[data-view="bay"]');
  await page.click("#layers");
  await page.check("[data-part=contours]");
  await page.uncheck("#level");
  await page.click("#close-layers");
  const r = await page.locator("#viewport").boundingBox();
  await page.mouse.click(r.x + r.width * 0.45, r.y + r.height * 0.5);
  const reading = await page.innerText("#probe");
  assert.match(reading, /m (deep|above the sea)/);
  assert.match(reading, /° N/);
  await open(page, (await pose(page)).link);
  assert.equal(
    await page.getAttribute('[data-view="bay"]', "aria-pressed"),
    "true",
  );
  assert(await page.isChecked("[data-part=contours]"));
  assert(!(await page.isChecked("[data-part=soundings]")));
  assert(!(await page.isChecked("#level")));
  const bed = () =>
    page.evaluate(() => [
      scenery.shown(50, 0),
      scenery.surveyed(50, 0),
      -run.depth_m - 0.045,
    ]);
  let [shown, surveyed, level] = await bed();
  assert.equal(shown, surveyed);
  // The 2025 survey puts the reach about 0.5 m below the model bed.
  assert(Math.abs(surveyed - level) < 1, "The reach left the surveyed depth");
  await page.click("#layers");
  await page.check("#level");
  [shown, , level] = await bed();
  assert(Math.abs(shown - level) < 1e-6);
  console.log("Verified the bay view, depth reading and levelled bed.");
}

async function whole(page) {
  await open(
    page,
    url.replace("case=case1", "case=route-case1").replace("surface", "bay"),
  );
  const state = await page.evaluate(() => {
    const leg = frame.lines.find((l) => l.id === "O3");
    const [x, y, z] = leg.nodes[0];
    const first = run.route.section_first_node;
    return {
      drawn: Boolean(barrier),
      legs: run.route.legs.length,
      others: frame.route.lines.length,
      bed: scenery.shown(x, y) - z,
      seam: frame.boom[0].map((v, i) => v - frame.route.boom[first][i]),
    };
  });
  assert(state.drawn && state.legs === state.others + 6);
  assert(
    !(await page.isChecked("#level")),
    "Whole-route legs need the surveyed bed",
  );
  assert(Math.abs(state.bed) < 0.3, "The O3 anchor left the drawn bed");
  assert(
    state.seam.every((v) => Math.abs(v) < 0.011),
    "The section left the route",
  );
  await page.click("#layers");
  await page.check("#loads");
  assert.match(
    await page.locator("#load-worst").textContent(),
    /^(O\d\d leg|O\d anchor) · \d+% of 58\.84 kN$/,
  );
  await page.uncheck("#loads");
  await page.click("#close-layers");
  await page.selectOption("#case", "case1");
  await page.waitForFunction(() => run.case === "case1" && !barrier);
  assert(await page.isChecked("#level"));
  console.log("Verified the whole-route case, its bed and the section seam.");
}

async function touch(page) {
  await open(page);
  const before = await pose(page);
  const client = await page.context().newCDPSession(page);
  const box = await page.locator("#viewport").boundingBox();
  const point = {
    x: Math.round(box.width / 2),
    y: Math.round(box.y + box.height / 2),
    id: 1,
  };
  await client.send("Input.dispatchTouchEvent", {
    type: "touchStart",
    touchPoints: [point],
  });
  for (const dx of [24, 48])
    await client.send("Input.dispatchTouchEvent", {
      type: "touchMove",
      touchPoints: [{ ...point, x: point.x + dx }],
    });
  await client.send("Input.dispatchTouchEvent", {
    type: "touchEnd",
    touchPoints: [],
  });
  translated(before, await pose(page));
  console.log("Verified one-finger translation.");
}

async function closeup(page) {
  await page.goto(new URL("rigging.html#buoy", url).href);
  await page.click("#body-switch");
  await page.click("#matched");
  await page.waitForURL(/three\.html\?/, { waitUntil: "load" });
  await page.waitForFunction(() => document.getElementById("loading").hidden);
  assert(!(await page.isChecked("[data-part=buoys]")));
  assert(await page.isChecked("[data-part=hardware]"));
  const clear = await page.evaluate(() => {
    const leg = current();
    const r = canvas.getBoundingClientRect();
    return [leg.bridle_upper[1], leg.bridle_lower[1]].every((p) => {
      const v = point(p).project(camera);
      return (
        document.elementFromPoint(
          r.x + ((1 + v.x) * r.width) / 2,
          r.y + ((1 - v.y) * r.height) / 2,
        ) === canvas
      );
    });
  });
  assert(clear, "A buoy fitting is hidden behind the controls");
  console.log("Verified the gallery link and both exposed eyes.");
}

async function reach(page) {
  for (const [width, height] of [
    [390, 844],
    [320, 590],
    [568, 320],
    [810, 375],
    [1220, 770],
  ]) {
    await page.setViewportSize({ width, height });
    await page.click('[data-view="reach"]');
    // A trial click catches labels behind the navigation, water or layer controls.
    const stations = page.locator("#anchors button");
    assert.equal(await stations.count(), 6);
    for (const station of await stations.all())
      await station.click({ trial: true, timeout: 8000 });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    console.log("Six selectable moorings at", width, "×", height);
  }
}

async function release(page) {
  await open(
    page,
    pathToFileURL("reports/three.html").href + "?case=release-current",
  );
  const steps = page.locator("#releases button");
  assert.equal(await steps.count(), 6);
  assert.equal(await page.locator("#anchors .released").count(), 0);
  // A release replay opens with every held member coloured by its share of the comparison load.
  const key = page.locator("#load-worst");
  await page.evaluate(() => jump(releaseFrame(run.failure.releases[0])));
  assert.match(
    await key.textContent(),
    /^O3 anchor · (9\d|100)% of 58\.84 kN$/,
  );
  assert.equal(
    await page.locator('#anchors button[data-load$="%"]').count(),
    6,
  );
  const link = new URL(await page.evaluate(() => viewLink()));
  assert.equal(link.searchParams.get("load"), "1");
  assert.equal(link.searchParams.has("ref"), false);
  await page.click("#layers");
  await page.fill('[data-limit="tie"]', "30");
  await page.press('[data-limit="tie"]', "Tab");
  assert.match(await key.textContent(), /^O3 upper tie · 1\d\d% of 30\.00 kN$/);
  assert.equal(
    new URL(await page.evaluate(() => viewLink())).searchParams.get("ref"),
    "58.8399,156.9064,0,30",
  );
  await page.fill('[data-limit="tie"]', "");
  await page.press('[data-limit="tie"]', "Tab");
  await page.uncheck("#loads");
  assert.equal(await page.locator("#load-key").isHidden(), true);
  assert.equal(await page.evaluate(() => layers.gauge), null);
  await page.check("#loads");
  await page.click("#close-layers");
  // The last entry is the inshore leg, after every offshore anchor has let go.
  await steps.last().click();
  const state = await page.evaluate(() => ({
    leg: chosen,
    metric,
    loose: frame.lines.filter((l) => l.anchor_site).map((l) => l.id),
    time: frame.t_s,
    last: run.failure.releases.at(-1),
  }));
  assert.equal(state.leg, "I1");
  assert.equal(state.metric, "anchor");
  assert(state.time <= state.last.t_s && state.last.t_s - state.time < 1 / 24);
  assert.deepEqual(state.loose, ["O1", "O2", "O3", "O4", "O5"]);
  assert.equal(await page.locator("#anchors .released").count(), 5);
  assert.equal(await page.locator("#releases .done").count(), 5);
  await page.evaluate(() => jump(index + 1));
  assert.equal(await page.locator("#anchors .released").count(), 6);
  assert.equal(await page.locator("#releases .done").count(), 6);
  assert.match(
    await key.textContent(),
    /^Net ropes · \d+% of 156\.91 kN · 6 released$/,
  );
  for (const station of await page.locator("#anchors button").all())
    await station.click({ trial: true, timeout: 8000 });
  console.log(
    "Release sequence replays, colours loads and marks each bed fitting.",
  );
}

async function main() {
  const browser = await chromium.launch({
    channel: "chromium",
    args: [
      "--ozone-platform=headless",
      "--enable-unsafe-swiftshader",
      "--use-gl=angle",
      "--use-angle=swiftshader",
    ],
  });
  const errors = [];
  try {
    for (const mobile of [false, true]) {
      const page = await browser.newPage({
        reducedMotion: "reduce",
        isMobile: mobile,
        hasTouch: mobile,
        viewport: mobile
          ? { width: 390, height: 844 }
          : { width: 1024, height: 780 },
      });
      page.setDefaultTimeout(90000);
      page.on("pageerror", (e) => errors.push(e.message));
      if (mobile) {
        await touch(page);
        await closeup(page);
        await open(page);
        await reach(page);
      } else {
        await desktop(page);
        await bay(page);
        await whole(page);
        await release(page);
      }
      await page.close();
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
