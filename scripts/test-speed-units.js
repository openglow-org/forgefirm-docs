#!/usr/bin/env node
/*
 * Copyright 2026 514 LLC d/b/a OpenGlow
 * Written by Scott Wiederhold
 * SPDX-License-Identifier: CC-BY-SA-4.0
 *
 * Test of the speed calculator (docs/assets/javascripts/speed-units.js)
 * against the speeds measured in the pulse files that the Glowforge service
 * made, and against the numbers the Glowforge app shows. The measurements
 * are on the Factory firmware page, "How the factory sets speed".
 *
 * Usage: node scripts/test-speed-units.js
 * Prints one line per failure and exits 1 if there were any.
 */
"use strict";

const path = require("path");
const su = require(path.join(__dirname, "..", "docs", "assets", "javascripts", "speed-units.js"));

const failures = [];
function check(ok, what) {
  if (!ok) {
    failures.push(what);
  }
}

// Slider number -> measured cruise speed in mm/s.
const MEASURED = {
  basic: [[100, 1.667], [150, 9.444], [200, 17.222], [300, 32.777], [400, 48.329],
          [500, 63.886], [700, 95.000], [1000, 141.663], [1400, 203.877]],
  plus: [[100, 1.667], [200, 17.363], [300, 33.056], [400, 48.753], [500, 64.442],
         [700, 95.821], [1000, 142.990], [2000, 299.985]],
};

// The scale gives every measured speed to within 0.1 percent.
for (const [model, points] of Object.entries(MEASURED)) {
  const scale = su.scaleFor(model);
  for (const [setting, measured] of points) {
    const got = su.convert(setting, scale).mmPerSec;
    const error = Math.abs(got - measured) / measured;
    check(error < 0.001, `${model} ${setting}: ${got.toFixed(3)} mm/s, measured ${measured} mm/s`);
  }
}

// The slider tops that the app shows.
check(su.scaleFor("basic").top === 1400, "Basic slider top is not 1400");
check(su.scaleFor("plus").top === 2000, "Plus slider top is not 2000");

// The app shows a Basic design's speeds on a Plus as these numbers.
const basic = su.scaleFor("basic");
const plus = su.scaleFor("plus");
for (const [onBasic, onPlus] of [[200, 199], [300, 298], [400, 397], [500, 496],
                                 [700, 694], [1000, 992], [1400, 1388]]) {
  const real = su.toMmPerMin(onBasic, basic);
  const shown = Math.round(100 + (real - 100) * (plus.top - 100) / (plus.maximum - 100));
  check(shown === onPlus, `Basic ${onBasic} shows as ${shown} on a Plus, the app shows ${onPlus}`);
}

// A known slider end selects its scale exactly: the app's default cut and
// engrave scales, the Basic, the Plus.
for (const [top, maximum] of [[500, 4000], [1000, 8500], [1400, 12233], [2000, 18000]]) {
  const scale = su.scaleFor("other", top);
  check(scale.maximum === maximum && !scale.estimate, `slider end ${top} does not select ${maximum} mm/min`);
  check(su.sliderTop(maximum) === top, `${maximum} mm/min does not give slider end ${top}`);
}

// Another slider end, and every Pro, give an estimate. The estimate from a
// known machine's slider end is within 4 percent of its real maximum.
check(su.scaleFor("other", 2400).estimate, "slider end 2400 is not an estimate");
for (const model of ["basic", "plus"]) {
  const scale = su.scaleFor("pro", su.scaleFor(model).top);
  const error = Math.abs(scale.maximum - su.MAXIMA[model]) / su.MAXIMA[model];
  check(scale.estimate && error < 0.04, `Pro estimate from the ${model} slider end is off by ${(100 * error).toFixed(1)} percent`);
}

// With no slider end there is no scale.
check(su.scaleFor("pro", NaN) === null && su.scaleFor("other", 100) === null, "a missing slider end gives a scale");

for (const f of failures) {
  console.log("FAIL: " + f);
}
console.log(failures.length ? `speed units: ${failures.length} failed` : "speed units: pass");
process.exit(failures.length ? 1 : 0);
