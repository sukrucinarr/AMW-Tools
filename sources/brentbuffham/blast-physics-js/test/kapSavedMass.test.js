/**
 * kapSavedMass.test.js — deck masses follow the hole mass saved in the KAP
 *
 * Author: Brent Buffham — blastingapps.com & kirra-design.com
 *
 * A KAP hole carries massPerHole, the explosive mass the designing app worked out
 * (gassed-product density, whole cartridges, stacking). parseKAP's geometric deck
 * masses are scaled so each hole sums to it; with no saved mass the geometry stands.
 * Fixtures are made up. Coordinates at UTM scale.
 */

import { describe, it, expect } from "vitest";
import { parseKAPObjects } from "../src/io/KAPReader.js";

var E0 = 478000, N0 = 6970000, Z0 = 400;
var ANFO = { productID: "p-anfo", name: "ANFO", productCategory: "BulkExplosive", density: 0.8 };
var STEM = { productID: "p-stem", name: "Stemming", productCategory: "NonExplosive", density: 2.0 };
var AREA = Math.PI / 4 * 0.089 * 0.089;
var M1 = AREA * 2 * 800;   // ANFO 3–5 m
var M2 = AREA * 6 * 800;   // ANFO 5–11 m

function hole(id, extra) {
    return Object.assign({
        entityType: "hole", entityName: "B1", holeID: String(id), holeType: "Production",
        startXLocation: E0, startYLocation: N0, startZLocation: Z0,
        endXLocation: E0, endYLocation: N0, endZLocation: Z0 - 11,
        holeDiameter: 89, benchHeight: 10, subdrillAmount: 1, holeTime: 0
    }, extra || {});
}
function charge(key, decks) {
    return [key, { holeID: "1", entityName: "B1", holeDiameterMm: 89, decks: decks, primers: [] }];
}
var TWO_DECKS = [
    { deckID: "s", deckType: "INERT", topDepth: 0, baseDepth: 3, product: STEM },
    { deckID: "a", deckType: "COUPLED", topDepth: 3, baseDepth: 5, product: ANFO },
    { deckID: "b", deckType: "COUPLED", topDepth: 5, baseDepth: 11, product: ANFO }
];

describe("parseKAP — deck masses follow the saved hole mass", () => {
    it("deck masses scale to massPerHole", () => {
        var saved = 1.1 * (M1 + M2);
        var kap = parseKAPObjects({ holes: [hole(1, { massPerHole: saved })], charging: [charge("B1:::1", TWO_DECKS)] });
        expect(kap.decks.length).toBe(2);
        expect(kap.decks[0].mass).toBeCloseTo(1.1 * M1, 9);
        expect(kap.decks[1].mass).toBeCloseTo(1.1 * M2, 9);
        expect(kap.decks[0].massGeometryKg).toBeCloseTo(M1, 9);
        expect(kap.holes[0].massSource).toBe("kirra");
        expect(kap.holes[0].massGeometryKg).toBeCloseTo(M1 + M2, 9);
    });

    it("zero massPerHole keeps geometric mass", () => {
        var kap = parseKAPObjects({ holes: [hole(1, { massPerHole: 0 })], charging: [charge("B1:::1", TWO_DECKS)] });
        expect(kap.decks[0].mass).toBeCloseTo(M1, 9);
        expect(kap.decks[1].mass).toBeCloseTo(M2, 9);
        expect(kap.holes[0].massSource).toBe("geometry");
    });

    it("useSavedMass false keeps geometric mass", () => {
        var kap = parseKAPObjects({ holes: [hole(1, { massPerHole: 1.1 * (M1 + M2) })], charging: [charge("B1:::1", TWO_DECKS)] },
            { useSavedMass: false });
        expect(kap.decks[0].mass).toBeCloseTo(M1, 9);
        expect(kap.holes[0].massSource).toBe("geometry");
    });

    it("explosive product in INERT deck still counts", () => {
        var kap = parseKAPObjects({ holes: [hole(1)], charging: [charge("B1:::1", [
            { deckID: "s", deckType: "COUPLED", topDepth: 0, baseDepth: 3, product: STEM },
            { deckID: "a", deckType: "INERT", topDepth: 3, baseDepth: 11, product: ANFO }
        ])] });
        expect(kap.decks.length).toBe(1);
        expect(kap.decks[0].mass).toBeCloseTo(AREA * 8 * 800, 9);
        expect(kap.decks[0].productName).toBe("ANFO");
    });

    it("plain holeID charging key still attaches decks", () => {
        var kap = parseKAPObjects({ holes: [hole(1)], charging: [charge("1", TWO_DECKS)] });
        expect(kap.decks.length).toBe(2);
    });

    it("hole with no explosive decks", () => {
        var kap = parseKAPObjects({ holes: [hole(1, { massPerHole: 0 })], charging: [charge("B1:::1", [
            { deckID: "s", deckType: "INERT", topDepth: 0, baseDepth: 11, product: STEM }
        ])] });
        expect(kap.decks.length).toBe(0);
        expect(kap.holes[0].massSource).toBe("none");
    });
});

describe("parseKAP — subdrill: the vertical subdrillAmount is the trusted value", () => {
    it("stale subdrillLength is ignored when subdrillAmount is present", () => {
        var kap = parseKAPObjects({ holes: [hole(1, { subdrillAmount: 0.3, subdrillLength: 300, holeAngle: 0 })] });
        expect(kap.holes[0].subdrillLength).toBeCloseTo(0.3, 12);
        expect(kap.holes[0].subdrillAmount).toBeCloseTo(0.3, 12);
    });

    it("angled hole: along-hole subdrill = vertical amount / cos(angle)", () => {
        var kap = parseKAPObjects({ holes: [hole(1, { subdrillAmount: 1, subdrillLength: 0, holeAngle: 20 })] });
        expect(kap.holes[0].subdrillLength).toBeCloseTo(1 / Math.cos(20 * Math.PI / 180), 12);
    });

    it("no subdrillAmount: subdrillLength is used", () => {
        var h = hole(1, { subdrillLength: 1.2 }); delete h.subdrillAmount;
        var kap = parseKAPObjects({ holes: [h] });
        expect(kap.holes[0].subdrillLength).toBeCloseTo(1.2, 12);
        expect(kap.holes[0].subdrillAmount).toBeNull();
    });
});

describe("parseKAP — a saved mass far from the geometry is not trusted", () => {
    // 3.2 m hole, ANFO 2.5–3.2 m: 0.7 m of 165 mm at 0.82 g/cc ≈ 12.3 kg, saved mass 83.3 kg (stale, from a longer hole)
    var A165 = Math.PI / 4 * 0.165 * 0.165;
    var ANFO82 = { productID: "p-a82", name: "ANFO82", productCategory: "BulkExplosive", density: 0.82 };
    function shortHole(saved) {
        return parseKAPObjects({
            holes: [hole(1, { holeDiameter: 165, endZLocation: Z0 - 3.2, massPerHole: saved })],
            charging: [["B1:::1", { holeID: "1", entityName: "B1", holeDiameterMm: 165, primers: [], decks: [
                { deckID: "s", deckType: "INERT", topDepth: 0, baseDepth: 2.5, product: STEM },
                { deckID: "a", deckType: "COUPLED", topDepth: 2.5, baseDepth: 3.2, product: ANFO82 }
            ] }]]
        });
    }

    it("saved mass over 2x geometry keeps geometry and flags the mismatch", () => {
        var kap = shortHole(83.3);
        expect(kap.decks[0].mass).toBeCloseTo(A165 * 0.7 * 820, 9);
        expect(kap.holes[0].massSource).toBe("geometry-saved-mismatch");
    });

    it("saved mass under half the geometry keeps geometry and flags the mismatch", () => {
        var kap = shortHole(A165 * 0.7 * 820 * 0.4);
        expect(kap.decks[0].mass).toBeCloseTo(A165 * 0.7 * 820, 9);
        expect(kap.holes[0].massSource).toBe("geometry-saved-mismatch");
    });

    it("saved mass within the band is trusted (gassed product, 1.2x)", () => {
        var kap = shortHole(A165 * 0.7 * 820 * 1.2);
        expect(kap.decks[0].mass).toBeCloseTo(A165 * 0.7 * 820 * 1.2, 9);
        expect(kap.holes[0].massSource).toBe("kirra");
    });
});
