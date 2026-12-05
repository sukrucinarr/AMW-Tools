/**
 * kapPattern.test.js — summariseKAPPattern: the medians a design tool fills in from a KAP
 *
 * Author: Brent Buffham — blastingapps.com & kirra-design.com
 *
 * Fixtures are made up; expected values are hand calculations. Coordinates at UTM scale.
 */

import { describe, it, expect } from "vitest";
import { parseKAPObjects } from "../src/io/KAPReader.js";
import { summariseKAPPattern } from "../src/io/KAPPattern.js";

var E0 = 478000, N0 = 6970000, Z0 = 400;
var ANFO = { productID: "p-anfo", name: "ANFO", productCategory: "BulkExplosive", density: 0.82 };
var BOOST = { productID: "p-bst", name: "Booster", productCategory: "HighExplosive", density: 1.62 };
var STEM = { productID: "p-stem", name: "Crushed rock", productCategory: "NonExplosive", density: 2.1 };
var CART = { productID: "p-c32", name: "Cartridge 32", productCategory: "HighExplosive", density: 1.2, diameterMm: 32, lengthMm: 400 };

// Holes in a row along E at the given spacing, vertical, 12 m long
function row(entity, type, n, spacing, diam, extra) {
    var out = [];
    for (var i = 0; i < n; i++) {
        out.push(Object.assign({
            entityType: "hole", entityName: entity, holeID: type + (i + 1), holeType: type,
            startXLocation: E0 + i * spacing, startYLocation: N0, startZLocation: Z0,
            endXLocation: E0 + i * spacing, endYLocation: N0, endZLocation: Z0 - 12,
            holeDiameter: diam, benchHeight: 10, subdrillAmount: 2, burden: spacing * 0.8, spacing: spacing
        }, extra || {}));
    }
    return out;
}
function chargeAll(holes, decks, diam) {
    return holes.map(function (h) {
        return [h.entityName + ":::" + h.holeID, { holeID: h.holeID, entityName: h.entityName, holeDiameterMm: diam || h.holeDiameter, decks: decks, primers: [] }];
    });
}
var STD = [
    { deckID: "s", deckType: "INERT", topDepth: 0, baseDepth: 4.5, product: STEM },
    { deckID: "c", deckType: "COUPLED", topDepth: 4.5, baseDepth: 12, product: ANFO }
];

describe("summariseKAPPattern", () => {
    it("production filter excludes wall-control rows", () => {
        var prod = row("B1", "Production", 6, 5.0, 229);
        var bat = row("B1", "Batter", 4, 2.6, 127, { startYLocation: N0 + 50, endYLocation: N0 + 50 });
        var all = prod.concat(bat);
        var s = summariseKAPPattern(parseKAPObjects({ holes: all, charging: chargeAll(all, STD) }));
        expect(s.holeCount).toBe(6);
        expect(s.usedFallback).toBe(false);
        expect(s.spacing).toBe(5);
        expect(s.holeDiamMm).toBe(229);
        expect(s.nearestNeighbourM).toBeCloseTo(5, 9);
    });

    it("stemming is depth to first explosive deck", () => {
        var h = row("B1", "Production", 3, 5, 165);
        var s = summariseKAPPattern(parseKAPObjects({ holes: h, charging: chargeAll(h, STD) }));
        expect(s.stemming).toBeCloseTo(4.5, 9);
        expect(s.chargeLength).toBeCloseTo(7.5, 9);
        expect(s.holeLength).toBeCloseTo(12, 9);
        expect(s.holeAngleDeg).toBeCloseTo(0, 9);
    });

    it("density is length weighted", () => {
        var h = row("B1", "Production", 2, 5, 102);
        var decks = [
            { deckID: "s", deckType: "INERT", topDepth: 0, baseDepth: 11.7, product: STEM },
            { deckID: "a", deckType: "COUPLED", topDepth: 11.7, baseDepth: 11.99, product: ANFO },
            { deckID: "b", deckType: "DECOUPLED", topDepth: 11.99, baseDepth: 12, product: BOOST }
        ];
        var s = summariseKAPPattern(parseKAPObjects({ holes: h, charging: chargeAll(h, decks) }));
        expect(s.density).toBeCloseTo((0.82 * 0.29 + 1.62 * 0.01) / 0.30, 6);
    });

    it("presplit select matches contour and perimeter", () => {
        var h = row("W", "Contour", 1, 2, 127)
            .concat(row("W", "Perimeter", 1, 2, 127, { startXLocation: E0 + 2, endXLocation: E0 + 2 }))
            .concat(row("W", "Pre-Split", 1, 2, 127, { startXLocation: E0 + 4, endXLocation: E0 + 4 }))
            .concat(row("W", "Production", 1, 2, 229, { startXLocation: E0 + 40, endXLocation: E0 + 40 }));
        var s = summariseKAPPattern(parseKAPObjects({ holes: h }), { select: "presplit" });
        expect(s.holeCount).toBe(3);
        expect(s.holeDiamMm).toBe(127);
    });

    var PRE = [
        { deckID: "a", deckType: "INERT", topDepth: 0, baseDepth: 2.2, product: STEM },
        { deckID: "c", deckType: "DECOUPLED", topDepth: 2.2, baseDepth: 27.4, product: CART }
    ];
    function preHoles(extra) {
        return row("W", "Presplit", 3, 2, 127, Object.assign({ endZLocation: Z0 - 28 }, extra || {}));
    }

    it("presplit linear charge uses saved mass", () => {
        var h = preHoles({ massPerHole: 25.4 });
        var s = summariseKAPPattern(parseKAPObjects({ holes: h, charging: chargeAll(h, PRE) }), { select: "presplit" });
        expect(s.chargeDiamMm).toBe(32);
        expect(s.linearChargeKgM).toBeCloseTo(25.4 / 25.2, 9);
        expect(s.massPerHole).toBeCloseTo(25.4, 9);
    });

    it("presplit linear charge without saved mass uses cartridge diameter", () => {
        var h = preHoles({ massPerHole: 0 });
        var s = summariseKAPPattern(parseKAPObjects({ holes: h, charging: chargeAll(h, PRE) }), { select: "presplit" });
        expect(s.linearChargeKgM).toBeCloseTo(Math.PI * 0.016 * 0.016 * 1200, 6);
    });

    it("falls back to all holes when no production holes", () => {
        var h = row("B1", "Batter", 4, 3, 127);
        var s = summariseKAPPattern(parseKAPObjects({ holes: h }));
        expect(s.usedFallback).toBe(true);
        expect(s.holeCount).toBe(4);
    });

    it("summary without charging keeps geometry", () => {
        var h = row("B1", "Production", 4, 4.5, 165);
        var s = summariseKAPPattern(parseKAPObjects({ holes: h }));
        expect(s.spacing).toBe(4.5);
        expect(s.holeDiamMm).toBe(165);
        expect(s.benchHeight).toBe(10);
        expect(s.stemming).toBeNull();
        expect(s.density).toBeNull();
        expect(s.linearChargeKgM).toBeNull();
    });

    it("entityName limits to one blast", () => {
        var h = row("B1", "Production", 4, 5, 229).concat(row("B2", "Production", 2, 4, 165, { startYLocation: N0 + 80, endYLocation: N0 + 80 }));
        var s = summariseKAPPattern(parseKAPObjects({ holes: h }), { entityName: "B2" });
        expect(s.holeCount).toBe(2);
        expect(s.holeDiamMm).toBe(165);
    });
});

describe("summariseKAPPattern — subdrill", () => {
    it("subdrill is the vertical subdrillAmount", () => {
        var h = row("B1", "Production", 3, 5, 165, { subdrillAmount: 0.3, subdrillLength: 300 });
        var s = summariseKAPPattern(parseKAPObjects({ holes: h }));
        expect(s.subdrill).toBeCloseTo(0.3, 12);
    });
});
