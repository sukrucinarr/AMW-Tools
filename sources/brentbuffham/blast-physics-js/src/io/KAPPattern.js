/**
 * KAPPattern.js — Summarise a KAP blast pattern into the medians a design tool fills in
 *
 * Author: Brent Buffham — blastingapps.com & kirra-design.com
 * License: MIT
 *
 * Takes parseKAP / parseKAPObjects output and returns one value per design input,
 * each the median over the selected holes:
 *
 *   select "production" (default)  holeType "Production" (case-insensitive)
 *   select "presplit"              holeType containing PRESPLIT, CONTOUR or PERIMETER
 *                                  (letters only, so "Pre-Split" matches)
 *   select function(hole)          your own filter
 *
 * When nothing matches, every hole is used and usedFallback is true, so a
 * caller can say so. Per hole:
 *   stemming        collar to the top of the first explosive deck
 *   chargeLength    sum of explosive deck lengths
 *   density         Σ(ρ·length) / Σ length over explosive decks (product density)
 *   chargeDiamMm    the longest explosive deck's charge diameter
 *   linearChargeKgM Σ deck mass / chargeLength (deck mass already follows the saved hole mass)
 *   massPerHole     Σ deck mass, or the hole's saved massPerHole when it has no decks
 *   subdrill        the vertical subdrillAmount, or subdrillLength when there is none
 */

function median(values) {
    var a = values.filter(function (v) { return v != null && isFinite(v); }).sort(function (x, y) { return x - y; });
    if (!a.length) return null;
    var m = a.length >> 1;
    return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
}
function positive(v) { return v > 0 ? v : null; }
function dist3(ax, ay, az, bx, by, bz) {
    var dx = bx - ax, dy = by - ay, dz = bz - az;
    return Math.sqrt(dx * dx + dy * dy + dz * dz);
}

/** @returns {function(Object):boolean} */
function selector(select) {
    if (typeof select === "function") return select;
    if (select === "presplit") {
        return function (h) {
            var t = String(h.holeType || "").toUpperCase().replace(/[^A-Z]/g, "");
            return t.indexOf("PRESPLIT") >= 0 || t.indexOf("CONTOUR") >= 0 || t.indexOf("PERIMETER") >= 0;
        };
    }
    return function (h) { return String(h.holeType || "Production").toLowerCase() === "production"; };
}

/**
 * Median nearest collar-to-collar distance (plan), ignoring pairs closer than 0.05 m.
 * @param {Object[]} holes - HoleEntry[]
 * @returns {number|null}
 */
function nearestNeighbourMedian(holes) {
    var d = [];
    for (var i = 0; i < holes.length; i++) {
        var best = Infinity;
        for (var j = 0; j < holes.length; j++) {
            if (i === j) continue;
            var dd = Math.hypot(holes[j].collarX - holes[i].collarX, holes[j].collarY - holes[i].collarY);
            if (dd > 0.05 && dd < best) best = dd;
        }
        if (best < Infinity) d.push(best);
    }
    return median(d);
}

/**
 * Summarise a parsed KAP pattern.
 *
 * @param {{holes:Object[], decks:Object[]}} kap - parseKAP / parseKAPObjects output
 * @param {Object} [options]
 * @param {"production"|"presplit"|function(Object):boolean} [options.select="production"]
 * @param {string} [options.entityName] - only this blast
 * @returns {{ holeCount:number, usedFallback:boolean, holeIndexes:number[], burden:?number, spacing:?number,
 *   holeDiamMm:?number, benchHeight:?number, subdrill:?number, holeAngleDeg:?number, holeLength:?number,
 *   stemming:?number, chargeLength:?number, density:?number, chargeDiamMm:?number, linearChargeKgM:?number,
 *   massPerHole:?number, nearestNeighbourM:?number }}
 */
export function summariseKAPPattern(kap, options) {
    var o = options || {};
    var holes = (kap && kap.holes) || [], decks = (kap && kap.decks) || [];
    var pool = [];
    for (var i = 0; i < holes.length; i++) {
        if (o.entityName != null && holes[i].entityName !== o.entityName) continue;
        pool.push(i);
    }
    var pick = selector(o.select);
    var idx = pool.filter(function (k) { return pick(holes[k]); });
    var usedFallback = false;
    if (!idx.length) { idx = pool.slice(); usedFallback = pool.length > 0; }

    var byHole = {};
    for (var d = 0; d < decks.length; d++) {
        var hk = decks[d].holeIndex;
        (byHole[hk] || (byHole[hk] = [])).push(decks[d]);
    }

    var col = { burden: [], spacing: [], holeDiamMm: [], benchHeight: [], subdrill: [], holeAngleDeg: [], holeLength: [],
        stemming: [], chargeLength: [], density: [], chargeDiamMm: [], linearChargeKgM: [], massPerHole: [] };
    var sel = [];
    for (var n = 0; n < idx.length; n++) {
        var h = holes[idx[n]];
        sel.push(h);
        col.burden.push(positive(h.burden));
        col.spacing.push(positive(h.spacing));
        col.holeDiamMm.push(positive(h.holeDiamMm));
        var bh = h.benchHeight > 0 ? h.benchHeight : (h.gradeZ != null ? Math.abs(h.collarZ - h.gradeZ) : null);
        col.benchHeight.push(positive(bh));
        col.subdrill.push(positive(h.subdrillAmount != null ? h.subdrillAmount : h.subdrillLength));
        var len = dist3(h.collarX, h.collarY, h.collarZ, h.toeX, h.toeY, h.toeZ);
        col.holeLength.push(positive(len));
        if (len > 0) col.holeAngleDeg.push(Math.acos(Math.min(1, Math.abs(h.toeZ - h.collarZ) / len)) * 180 / Math.PI);

        var hd = byHole[idx[n]] || [];
        if (!hd.length) {
            col.massPerHole.push(positive(h.massPerHole));
            continue;
        }
        var stem = Infinity, cLen = 0, rhoLen = 0, mass = 0, longest = null, longLen = -1;
        for (var q = 0; q < hd.length; q++) {
            var dk = hd[q];
            var top = dist3(h.collarX, h.collarY, h.collarZ, dk.topX, dk.topY, dk.topZ);
            var dl = dist3(dk.topX, dk.topY, dk.topZ, dk.baseX, dk.baseY, dk.baseZ);
            if (top < stem) stem = top;
            cLen += dl; rhoLen += dk.density * dl; mass += dk.mass;
            if (dl > longLen) { longLen = dl; longest = dk; }
        }
        col.stemming.push(stem < Infinity ? stem : null);
        col.chargeLength.push(positive(cLen));
        col.density.push(cLen > 0 ? rhoLen / cLen : null);
        col.chargeDiamMm.push(longest ? positive(longest.chargeDiamMm) : null);
        col.linearChargeKgM.push(cLen > 0 && mass > 0 ? mass / cLen : null);
        col.massPerHole.push(positive(mass));
    }

    var out = { holeCount: idx.length, usedFallback: usedFallback, holeIndexes: idx };
    Object.keys(col).forEach(function (k) { out[k] = median(col[k]); });
    out.nearestNeighbourM = nearestNeighbourMedian(sel);
    return out;
}
