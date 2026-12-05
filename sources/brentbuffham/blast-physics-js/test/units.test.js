/**
 * units.test.js — SI ↔ US Customary conversions against the PUBLISHED definitions
 *
 * Author: Brent Buffham — blastingapps.com & kirra-design.com
 *
 * Expected values are the exact legal definitions, NIST's printed conversion
 * factors, or hand calculations from them shown in the comments. None is taken
 * from running the code under test.
 *
 * SOURCES
 *  [SP811]  NIST Special Publication 811 (2008), Appendix B.8/B.9 conversion factors.
 *  [HB44]   NIST Handbook 44, Appendix C: 1 yd = 0.9144 m exactly; 1 lb = 0.45359237 kg exactly;
 *           1 ft = 0.3048 m exactly; 1 in = 25.4 mm exactly; 1 short ton = 2000 lb.
 *  [FRN19]  Federal Register 85 FR 62698 (2020): the US survey foot (1200/3937 m) is
 *           deprecated from 2023-01-01; legacy State Plane data may still use it.
 *  [ISEE]   ISEE Blasters' Handbook, ground vibration: the average site law PPV = 160·SD^-1.6
 *           (in/s, ft/lb½) and its upper bound 242·SD^-1.6; the metric forms are
 *           1140·SD^-1.6 and 1725·SD^-1.6 (mm/s, m/kg½).
 */

import { describe, it, expect } from "vitest";
import { FOOT, LB_KG, QUANTITIES, toUS, fromUS, symbol, convertSiteK } from "../src/core/Units.js";
import * as api from "../src/index.js";

describe("the two feet [HB44, FRN19]", () => {
    it("international foot is 0.3048 m exactly", () => {
        expect(fromUS("length", 1, "international")).toBe(0.3048);
    });
    it("US survey foot is 1200/3937 m: 3937 survey ft = 1200 m", () => {
        expect(fromUS("length", 3937, "usSurvey")).toBeCloseTo(1200, 9);
    });
    it("the feet differ by 2 ppm: 3.937 ft at a 600,000 m easting", () => {
        // 600000 m = 1,968,503.937 international ft = 1,968,500.000 survey ft (600000·3937/1200).
        expect(toUS("length", 600000, "usSurvey") - toUS("length", 600000, "international")).toBeCloseTo(-3.937, 3);
    });
    it("length REQUIRES a foot — it never guesses one", () => {
        expect(() => toUS("length", 1)).toThrow(RangeError);
        expect(() => fromUS("length", 1, "imperial")).toThrow(RangeError);
    });
    it("a survey-foot choice does not touch any other quantity", () => {
        // Only coordinates and survey lengths carry the survey foot; the inch is 25.4 mm exactly.
        expect(fromUS("densityRock", 1, "usSurvey")).toBe(fromUS("densityRock", 1, "international"));
        expect(fromUS("diameter", 1, "usSurvey")).toBe(25.4);
    });
    it("other quantities need no foot argument at all", () => {
        expect(fromUS("mass", 1)).toBe(0.45359237);
    });
});

describe("conversion factors [SP811, HB44]", () => {
    it("1 in = 25.4 mm exactly; a 6.75 in bit is 171.45 mm", () => {
        expect(fromUS("diameter", 6.75)).toBeCloseTo(171.45, 9);
    });
    it("1 lb = 0.45359237 kg exactly", () => expect(fromUS("mass", 1)).toBe(0.45359237));
    it("1 short ton = 0.90718474 t (2000 lb)", () => expect(fromUS("massLarge", 1)).toBeCloseTo(0.90718474, 12));
    it("1 ft² = 0.09290304 m² exactly", () => expect(fromUS("area", 1)).toBeCloseTo(0.09290304, 12));
    it("1 yd³ = 0.764554857984 m³ exactly", () => expect(fromUS("volume", 1)).toBeCloseTo(0.764554857984, 12));
    it("1 lb/ft = 1.488164 kg/m", () => expect(fromUS("linearCharge", 1)).toBeCloseTo(1.488164, 6));
    it("1 lb/ft³ = 16.01846 kg/m³", () => expect(fromUS("densityRock", 1)).toBeCloseTo(16.01846, 5));
    it("1 lb/yd³ = 0.5932764 kg/m³", () => expect(fromUS("powderFactorVol", 1)).toBeCloseTo(0.5932764, 7));
    it("1 lb/short ton = 0.5 kg/t exactly", () => expect(fromUS("powderFactorMass", 1)).toBeCloseTo(0.5, 12));
    it("1 in/s = 25.4 mm/s", () => expect(fromUS("ppv", 1)).toBe(25.4));
    it("1 ft/s = 0.3048 m/s", () => expect(fromUS("velocity", 1)).toBe(0.3048));
    it("1 psi = 6.894757 kPa", () => expect(fromUS("pressure", 1)).toBeCloseTo(6.894757, 6));
    it("50 ft/lb½ (the US regulatory scaled distance) is 22.63 m/kg½", () => {
        // 0.3048 / √0.45359237 = 0.3048 / 0.673493 = 0.452566 → 50 × 0.452566 = 22.628
        expect(fromUS("scaledDistance", 50)).toBeCloseTo(22.63, 2);
    });
    it("1 ft/lb⅓ = 0.39670 m/kg⅓", () => {
        // ∛0.45359237 = 0.768343 (0.768343³ = 0.453592) → 0.3048 / 0.768343 = 0.396698
        expect(fromUS("scaledDistanceCube", 1)).toBeCloseTo(0.39670, 5);
    });
    it("explosive density stays g/cc in both systems", () => {
        expect(toUS("densityExplosive", 1.2)).toBe(1.2);
        expect(symbol("densityExplosive", "us")).toBe("g/cc");
    });
    it("explosive density in lb/ft³, when chosen: 1.20 g/cc = 74.91 lb/ft³", () => {
        // 1 lb/ft³ = 16.01846 kg/m³ = 0.01601846 g/cc → 1.2 / 0.01601846 = 74.9136
        expect(toUS("densityExplosiveLbFt3", 1.2)).toBeCloseTo(74.9136, 4);
    });
});

describe("round trips and edge values", () => {
    it("zero survives both ways (it is a value, not a blank)", () => {
        expect(toUS("length", 0, "international")).toBe(0);
        expect(fromUS("length", 0, "usSurvey")).toBe(0);
        expect(toUS("mass", 0)).toBe(0);
    });
    it("a negative elevation keeps its sign", () => {
        expect(fromUS("length", -100, "international")).toBeCloseTo(-30.48, 12);
    });
    it("a State Plane coordinate round-trips to 1e-6 ft with the same foot", () => {
        var ft = 3140000.123456;
        expect(toUS("length", fromUS("length", ft, "usSurvey"), "usSurvey")).toBeCloseTo(ft, 6);
    });
    it("a non-number is refused, never silently turned into 0", () => {
        expect(() => toUS("mass", null)).toThrow(TypeError);
        expect(() => fromUS("mass", "12")).toThrow(TypeError);
    });
    it("an unknown quantity is refused", () => {
        expect(() => toUS("lenght", 1, "international")).toThrow(RangeError);
        expect(() => symbol("lenght", "us")).toThrow(RangeError);
    });
});

describe("unit symbols", () => {
    it("metric and US symbols", () => {
        expect(symbol("length", "metric")).toBe("m");
        expect(symbol("length", "us")).toBe("ft");
        expect(symbol("diameter", "us")).toBe("in");
        expect(symbol("powderFactorVol", "us")).toBe("lb/yd³");
        expect(symbol("powderFactorMass", "us")).toBe("lb/ton");
    });
    it("an unknown system is refused", () => expect(() => symbol("length", "imperial")).toThrow(RangeError));
});

describe("site-law constant K is converted, not relabelled [ISEE]", () => {
    it("average law: K 1140 (mm/s, m/kg½) is K ≈ 160 (in/s, ft/lb½) at b = 1.6", () => {
        expect(convertSiteK(1140, 1.6, "us", "sqrt")).toBeCloseTo(160, -1);
    });
    it("upper bound: K 1725 is K ≈ 242 at b = 1.6", () => {
        expect(convertSiteK(1725, 1.6, "us", "sqrt")).toBeCloseTo(242, -1);
    });
    it("US back to metric: K 160 is K ≈ 1140", () => {
        expect(convertSiteK(160, 1.6, "metric", "sqrt")).toBeCloseTo(1140, -1);
    });
    it("the converted law predicts the SAME vibration at the same place", () => {
        // 100 m and 50 kg → SD = 100/√50 = 14.142 m/kg½; ln 14.142 = 2.6492, ×1.6 = 4.2387,
        // e^-4.2387 = 0.014431 → PPV = 1140 × 0.014431 = 16.45 mm/s.
        // Same shot in US units: 328.084 ft, 110.231 lb → SD = 31.249 ft/lb½.
        var kUS = convertSiteK(1140, 1.6, "us", "sqrt");
        var ppvSI = 1140 * Math.pow(100 / Math.sqrt(50), -1.6);
        var ppvUS = kUS * Math.pow((100 / 0.3048) / Math.sqrt(50 / 0.45359237), -1.6);
        expect(ppvSI).toBeCloseTo(16.45, 2);
        expect(ppvUS * 25.4).toBeCloseTo(ppvSI, 9);
    });
    it("cube-root law: the same-shot identity holds with ft/lb⅓", () => {
        var kUS = convertSiteK(1140, 1.6, "us", "cube");
        var ppvSI = 1140 * Math.pow(100 / Math.cbrt(50), -1.6);
        var ppvUS = kUS * Math.pow((100 / 0.3048) / Math.cbrt(50 / 0.45359237), -1.6);
        expect(ppvUS * 25.4).toBeCloseTo(ppvSI, 9);
    });
    it("b = 0 leaves K a pure velocity: 25.4 mm/s is 1 in/s", () => {
        expect(convertSiteK(25.4, 0, "us", "sqrt")).toBeCloseTo(1, 12);
    });
    it("an unknown mode or system is refused", () => {
        expect(() => convertSiteK(1140, 1.6, "us", "square")).toThrow(RangeError);
        expect(() => convertSiteK(1140, 1.6, "imperial", "sqrt")).toThrow(RangeError);
    });
});

describe("table and public API", () => {
    it("the exact base constants", () => {
        expect(FOOT.international).toBe(0.3048);
        expect(FOOT.usSurvey).toBe(1200 / 3937);
        expect(LB_KG).toBe(0.45359237);
    });
    it("every quantity has metric and US symbols", () => {
        for (var q of Object.keys(QUANTITIES)) {
            expect(typeof QUANTITIES[q].si, q).toBe("string");
            expect(typeof QUANTITIES[q].us, q).toBe("string");
        }
    });
    it("is exported from the package root", () => {
        expect(api.toUS).toBe(toUS);
        expect(api.fromUS).toBe(fromUS);
        expect(api.convertSiteK).toBe(convertSiteK);
        expect(api.FOOT).toBe(FOOT);
    });
});
