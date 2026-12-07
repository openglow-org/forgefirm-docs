---
title: Glowforge speed units
---

# Glowforge speed units

The Glowforge app, the website at app.glowforge.com, does not show speed in
a real unit. It shows a number, for example 200 or 1000. A Grbl sender, the
program that sends jobs to the machine in GRBL mode, needs a real speed, for
example in millimeters per minute. This page converts the Glowforge number
into a real speed.

!!! danger "Read the Safety page first"

    ForgeFIRM is not the manufacturer's firmware. Read [Safety](../safety/index.md)
    before you run a job.

## Convert a speed

1. In the Glowforge app, find the speed of the step that you want to copy: a
   cut, a score, or an engrave.
2. In the calculator, select your machine.
3. Type the Glowforge speed.
4. Read the real speed in the unit that your Grbl sender uses.

<div class="gfs-calculator">
  <label>Your machine
    <select name="gfs-model">
      <option value="basic">Basic (speed slider ends at 1400)</option>
      <option value="plus">Plus (speed slider ends at 2000)</option>
      <option value="pro">Pro</option>
      <option value="other">Other, or not sure</option>
    </select>
  </label>
  <label class="gfs-top-row" hidden>Where your speed slider ends
    <input name="gfs-top" type="number" min="200" step="100" inputmode="numeric">
  </label>
  <label>Speed in the Glowforge app
    <input name="gfs-setting" type="number" min="100" step="any" value="200" inputmode="decimal">
    <span class="gfs-range"></span>
  </label>
  <table class="gfs-out">
    <tbody>
      <tr><th>Millimeters per minute (mm/min)</th><td data-out="mmPerMin">-</td></tr>
      <tr><th>Millimeters per second (mm/s)</th><td data-out="mmPerSec">-</td></tr>
      <tr><th>Inches per minute (in/min)</th><td data-out="inPerMin">-</td></tr>
      <tr><th>Inches per second (in/s)</th><td data-out="inPerSec">-</td></tr>
    </tbody>
  </table>
  <p class="gfs-note" aria-live="polite"></p>
  <noscript><p>The calculator needs JavaScript. The scale it uses is on
  <a href="../../technical/machine/factory-firmware/#how-the-factory-sets-speed">Factory firmware</a>.</p></noscript>
</div>

## Check where your speed slider ends

Each model has its own speed scale. The scale always starts at 100, and it
ends at a number that depends on the model. To read that number:

1. In the Glowforge app, drag the speed slider of a step to its highest
   number.
2. Read the number. A Basic ends at 1400 and a Plus at 2000.

If your slider ends at a different number, or if your machine is a Pro,
select **Pro** or **Other, or not sure** in the calculator. Then type the
number in **Where your speed slider ends**.

We have not measured a Pro. Thus, for a Pro, the calculator gives an
estimate, within about 4 percent of the real speed.

## Good to know

- **Cut, score, and engrave use the same scale.** On a Basic and on a Plus,
  one number gives the same speed for all three.
- **One design can show different numbers.** The Glowforge app keeps the
  real speed of a step, not the number that you see. Thus, if your account
  has more than one model, the number can change a little when you move the
  design to the other model. For example, 200 on a Basic shows as 199 on a
  Plus. The real speed is the same. In the calculator, select the model that
  the design shows the number for.
- **Short lines and tight curves are slower.** The head needs distance to
  speed up and to slow down. On a short line or a tight curve, it does not
  reach the speed that you set. This is true with the Glowforge app and with a
  Grbl sender.

## In GRBL mode

- **Use the unit of your sender.** Copy the value from the row that matches
  the speed unit of your Grbl sender. The settings of your sender show which
  unit it uses.
- **The top speed is 200 mm/s.** In GRBL mode, the head moves no faster than
  200 mm/s (12,000 mm/min) from side to side, or from front to back
  ([GRBL mode](grbl-mode.md#pausing-stopping-and-faults)). The highest
  Glowforge speeds are above this limit, and the machine runs them at the
  limit. The calculator tells you when a speed is above it.
- **Power does not convert.** The power number in the Glowforge app does not
  carry over to a Grbl sender. Find the power that you need with a test on
  scrap material ([GRBL mode](grbl-mode.md#laser-mapping-and-power)).

How the scale works, and how we measured it, is on
[Factory firmware](../technical/machine/factory-firmware.md#how-the-factory-sets-speed).
