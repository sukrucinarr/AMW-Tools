/**
 * Units.js — SI ↔ US Customary conversion table
 *
 * Author: Brent Buffham — blastingapps.com & kirra-design.com
 * License: MIT
 *
 * One table of exact factors for blast engineering quantities. Every model in
 * this library works in SI; convert at the edges (what a user sees, types, or
 * reads from a file) with toUS / fromUS, never inside a formula.
 *
 * Definitions (NIST Handbook 44, Appendix C; NIST SP 811):
 *   1 ft (international) = 0.3048 m exactly
 *   1 ft (US survey)     = 1200/3937 m — deprecated from 2023-01-01 (85 FR 62698),
 *                          still found in legacy State Plane coordinates
 *   1 in = 25.4 mm exactly;  1 lb = 0.45359237 kg exactly;  1 short ton = 2000 lb
 *
 * Only `length` (coordinates, elevations, survey lengths) takes a foot choice,
 * and it MUST be given — the table never guesses which foot a number is in.
 * Every other quantity uses the international foot: the inch is exactly 25.4 mm
 * and there is no "survey" pound per cubic foot.
 *
 * Every derived factor is computed from FOOT and LB_KG below, never typed by hand.
 */

/** Metres per foot. */
export const FOOT = Object.freeze({ international: 0.3048, usSurvey: 1200 / 3937 });

/** Kilograms per pound (avoirdupois), exact. */
export const LB_KG = 0.45359237;

var FT = FOOT.international;
var YD = 3 * FT;
var SHORT_TON_T = 2000 * LB_KG / 1000;

/**
 * Each quantity: SI unit (as stored), US Customary unit (as shown), and the
 * number of SI units in ONE US unit. `length` reads the foot it is given.
 */
export const QUANTITIES = Object.freeze({
    length:                { si: "m",       us: "ft",       perUS: function (foot) { return foot; } },
    diameter:              { si: "mm",      us: "in",       perUS: function () { return 25.4; } },
    mass:                  { si: "kg",      us: "lb",       perUS: function () { return LB_KG; } },
    massLarge:             { si: "t",       us: "ton",      perUS: function () { return SHORT_TON_T; } },
    area:                  { si: "m²",      us: "ft²",      perUS: function () { return FT * FT; } },
    volume:                { si: "m³",      us: "yd³",      perUS: function () { return YD * YD * YD; } },
    linearCharge:          { si: "kg/m",    us: "lb/ft",    perUS: function () { return LB_KG / FT; } },
    densityRock:           { si: "kg/m³",   us: "lb/ft³",   perUS: function () { return LB_KG / (FT * FT * FT); } },
    densityExplosive:      { si: "g/cc",    us: "g/cc",     perUS: function () { return 1; } },
    // The same density shown in lb/ft³ instead, for users who choose it (stored g/cc).
    densityExplosiveLbFt3: { si: "g/cc",    us: "lb/ft³",   perUS: function () { return LB_KG / (FT * FT * FT) / 1000; } },
    powderFactorVol:       { si: "kg/m³",   us: "lb/yd³",   perUS: function () { return LB_KG / (YD * YD * YD); } },
    powderFactorMass:      { si: "kg/t",    us: "lb/ton",   perUS: function () { return LB_KG / SHORT_TON_T; } },
    ppv:                   { si: "mm/s",    us: "in/s",     perUS: function () { return 25.4; } },
    scaledDistance:        { si: "m/kg½",   us: "ft/lb½",   perUS: function () { return FT / Math.sqrt(LB_KG); } },
    scaledDistanceCube:    { si: "m/kg⅓",   us: "ft/lb⅓",   perUS: function () { return FT / Math.cbrt(LB_KG); } },
    velocity:              { si: "m/s",     us: "ft/s",     perUS: function () { return FT; } },
    pressure:              { si: "kPa",     us: "psi",      perUS: function () { return LB_KG * 9.80665 / (0.0254 * 0.0254) / 1000; } }
});

function quantity(q) {
    var entry = Object.prototype.hasOwnProperty.call(QUANTITIES, q) ? QUANTITIES[q] : null;
    if (!entry) throw new RangeError("units: unknown quantity " + q);
    return entry;
}

function factor(q, foot) {
    var entry = quantity(q);
    if (q !== "length") return entry.perUS();
    if (!Object.prototype.hasOwnProperty.call(FOOT, foot)) {
        throw new RangeError("units: length needs foot 'international' or 'usSurvey', not " + foot);
    }
    return entry.perUS(FOOT[foot]);
}

function number(v) {
    if (typeof v !== "number") throw new TypeError("units: value must be a number, not " + typeof v);
    return v;
}

/**
 * SI value → US Customary value.
 * @param {string} q - quantity key from QUANTITIES
 * @param {number} siValue
 * @param {"international"|"usSurvey"} [foot] - required for `length` only
 * @returns {number}
 */
export function toUS(q, siValue, foot) {
    return number(siValue) / factor(q, foot);
}

/**
 * US Customary value → SI value.
 * @param {string} q
 * @param {number} usValue
 * @param {"international"|"usSurvey"} [foot] - required for `length` only
 * @returns {number}
 */
export function fromUS(q, usValue, foot) {
    return number(usValue) * factor(q, foot);
}

/**
 * Unit symbol for a quantity in a system.
 * @param {string} q
 * @param {"metric"|"us"} system
 * @returns {string}
 */
export function symbol(q, system) {
    var entry = quantity(q);
    if (system === "metric") return entry.si;
    if (system === "us") return entry.us;
    throw new RangeError("units: system must be 'metric' or 'us', not " + system);
}

/**
 * Convert a site-law constant K between systems, for PPV = K · SD^-b.
 *
 * Relabelling is wrong: the exponent b is unit-free and stays, but K absorbs
 * the change of both the velocity unit and the scaled-distance unit:
 *   SD_si = s · SD_us  (s = m/kg^½ per ft/lb^½, or the ⅓ form)
 *   PPV_si [mm/s] = K_si · (s·SD_us)^-b  =  25.4 · PPV_us [in/s]
 *   ⇒ K_us = K_si · s^-b / 25.4
 * e.g. the average law K 1140 (mm/s, m/kg½), b 1.6 is K ≈ 160 (in/s, ft/lb½).
 *
 * Velocity laws only: an airblast law in dB is not a velocity and does not
 * convert this way.
 *
 * @param {number} K
 * @param {number} b - attenuation exponent (positive)
 * @param {"us"|"metric"} toSystem - system to convert INTO
 * @param {"sqrt"|"cube"} [mode="sqrt"] - square-root or cube-root scaled distance
 * @returns {number}
 */
export function convertSiteK(K, b, toSystem, mode) {
    var m = mode === undefined ? "sqrt" : mode;
    var s;
    if (m === "sqrt") s = factor("scaledDistance");
    else if (m === "cube") s = factor("scaledDistanceCube");
    else throw new RangeError("units: site-law mode must be 'sqrt' or 'cube', not " + mode);
    var siPerUS = Math.pow(s, -number(b)) / 25.4; // K_us = K_si · siPerUS
    if (toSystem === "us") return number(K) * siPerUS;
    if (toSystem === "metric") return number(K) / siPerUS;
    throw new RangeError("units: toSystem must be 'us' or 'metric', not " + toSystem);
}
