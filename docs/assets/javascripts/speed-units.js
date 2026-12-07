/*
 * Copyright 2026 514 LLC d/b/a OpenGlow
 * Written by Scott Wiederhold
 * SPDX-License-Identifier: CC-BY-SA-4.0
 *
 * speed-units.js: the Glowforge speed calculator on the Usage page
 * "Glowforge speed units". It turns a speed number from the Glowforge app
 * into mm/min, mm/s, in/min and in/s, by the scale that page and
 * "How the factory sets speed" on the Factory firmware page describe.
 * The script does nothing on a page that has no calculator.
 */
(function () {
  "use strict";

  // Every scale starts at 100 on the slider and at 100 mm/min.
  var FLOOR = 100;
  // The app's slider top for a maximum of v mm/min: FLOOR + SCALE * (v - FLOOR),
  // rounded to the nearest 100.
  var SCALE = 3 / 28;
  // GRBL mode moves X and Y at 12000 mm/min at most.
  var GRBL_MAX = 12000;

  // The maximum speed of each machine, in mm/min.
  var MAXIMA = {
    basic: 12233,
    plus: 18000
  };

  // The scales whose maximum is known, by the slider top they give: the
  // Basic, the Plus, and the app's default cut and engrave scales.
  var KNOWN_TOPS = {
    500: 4000,
    1000: 8500,
    1400: 12233,
    2000: 18000
  };

  function sliderTop(maximum) {
    return Math.round((FLOOR + SCALE * (maximum - FLOOR)) / 100) * 100;
  }

  // The maximum that a slider top stands for, when only the top is known.
  // The top is rounded to 100, so this is good to about 4 percent.
  function maximumFromTop(top) {
    return FLOOR + (top - FLOOR) / SCALE;
  }

  // A scale: its maximum in mm/min and its slider top. A Basic or a Plus has
  // a known scale. For any other machine the slider top selects a known
  // scale, or gives an estimate. A Pro's scale is unmeasured, so its result is
  // always an estimate.
  function scaleFor(model, top) {
    var has = Object.prototype.hasOwnProperty;
    if (has.call(MAXIMA, model)) {
      return { maximum: MAXIMA[model], top: sliderTop(MAXIMA[model]), estimate: false };
    }
    if (!(top > FLOOR)) {
      return null;
    }
    if (model !== "pro" && has.call(KNOWN_TOPS, top)) {
      return { maximum: KNOWN_TOPS[top], top: top, estimate: false };
    }
    return { maximum: maximumFromTop(top), top: top, estimate: true };
  }

  // A slider number to mm/min on a scale.
  function toMmPerMin(setting, scale) {
    return FLOOR + (setting - FLOOR) * (scale.maximum - FLOOR) / (scale.top - FLOOR);
  }

  function convert(setting, scale) {
    var mmMin = toMmPerMin(setting, scale);
    return {
      mmPerMin: mmMin,
      mmPerSec: mmMin / 60,
      inPerMin: mmMin / 25.4,
      inPerSec: mmMin / 25.4 / 60
    };
  }

  var api = {
    FLOOR: FLOOR,
    GRBL_MAX: GRBL_MAX,
    MAXIMA: MAXIMA,
    KNOWN_TOPS: KNOWN_TOPS,
    sliderTop: sliderTop,
    maximumFromTop: maximumFromTop,
    scaleFor: scaleFor,
    toMmPerMin: toMmPerMin,
    convert: convert
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
    return;
  }

  function fixed(value, digits) {
    return value.toLocaleString("en-US", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits
    });
  }

  function attach(root) {
    if (root.getAttribute("data-ready") === "1") {
      return;
    }
    root.setAttribute("data-ready", "1");
    var model = root.querySelector("[name=gfs-model]");
    var topRow = root.querySelector(".gfs-top-row");
    var top = root.querySelector("[name=gfs-top]");
    var setting = root.querySelector("[name=gfs-setting]");
    var range = root.querySelector(".gfs-range");
    var note = root.querySelector(".gfs-note");
    var out = {
      mmPerMin: root.querySelector("[data-out=mmPerMin]"),
      mmPerSec: root.querySelector("[data-out=mmPerSec]"),
      inPerMin: root.querySelector("[data-out=inPerMin]"),
      inPerSec: root.querySelector("[data-out=inPerSec]")
    };

    function clear(message) {
      out.mmPerMin.textContent = "-";
      out.mmPerSec.textContent = "-";
      out.inPerMin.textContent = "-";
      out.inPerSec.textContent = "-";
      note.textContent = message || "";
    }

    function update() {
      var asksTop = !Object.prototype.hasOwnProperty.call(MAXIMA, model.value);
      topRow.hidden = !asksTop;
      var scale = scaleFor(model.value, parseFloat(top.value));
      if (!scale) {
        range.textContent = "";
        setting.removeAttribute("max");
        clear("Type the highest number on your speed slider.");
        return;
      }
      range.textContent = "from 100 to " + scale.top;
      setting.setAttribute("max", String(scale.top));
      var value = parseFloat(setting.value);
      if (isNaN(value)) {
        clear("");
        return;
      }
      if (value < FLOOR || value > scale.top) {
        clear("Type a number from 100 to " + scale.top + ".");
        return;
      }
      var r = convert(value, scale);
      out.mmPerMin.textContent = fixed(r.mmPerMin, 0);
      out.mmPerSec.textContent = fixed(r.mmPerSec, 1);
      out.inPerMin.textContent = fixed(r.inPerMin, 1);
      out.inPerSec.textContent = fixed(r.inPerSec, 2);
      var notes = [];
      if (scale.estimate) {
        notes.push("This is an estimate, within about 4 percent.");
      }
      if (r.mmPerMin > GRBL_MAX) {
        notes.push("This is faster than GRBL mode goes: 200 mm/s (12,000 mm/min).");
      }
      note.textContent = notes.join(" ");
    }

    model.addEventListener("change", update);
    top.addEventListener("input", update);
    setting.addEventListener("input", update);
    update();
  }

  function attachAll() {
    var roots = document.querySelectorAll(".gfs-calculator");
    for (var i = 0; i < roots.length; i++) {
      attach(roots[i]);
    }
  }

  if (typeof document$ !== "undefined" && document$.subscribe) {
    document$.subscribe(attachAll);
  } else if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", attachAll);
  } else {
    attachAll();
  }
})();
