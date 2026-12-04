import { describe, expect, it } from "vitest";
import { coreGenitiveUnit, coreUnit } from "../../../../platform/web/src/lib/i18n";

describe("core unit pluralization", () => {
  it("uses Russian standalone forms for whole and fractional values", () => {
    expect([0, 1, 2, 3, 4, 5, 21, 22, 25].map((value) => coreUnit(value, "ru-RU")))
      .toEqual(["cores", "coreOne", "coreFew", "coreFew", "coreFew", "cores",
        "coreOne", "coreFew", "cores"]);
    expect(coreUnit(0.5, "ru-RU")).toBe("coreFew");
    expect(coreUnit(1.5, "ru-RU")).toBe("coreFew");
    expect(coreUnit(3.5, "ru-RU")).toBe("coreFew");
    expect(coreUnit(1.004, "ru-RU")).toBe("coreOne");
    expect(coreUnit(2.999, "ru-RU")).toBe("coreFew");
  });

  it("uses genitive forms after a quantified capacity phrase", () => {
    expect([0, 1, 2, 5, 21, 0.5, 1.5, 24.5].map((value) => coreGenitiveUnit(value, "ru-RU")))
      .toEqual([
        "cores", "coreGenitive", "cores", "cores", "coreGenitive",
        "coreGenitive", "coreGenitive", "coreGenitive",
      ]);
    expect(coreGenitiveUnit(1, "en-US")).toBe("coreOne");
    expect(coreGenitiveUnit(2, "en-US")).toBe("cores");
  });

  it("uses the precision actually shown by the chart formatter", () => {
    expect(coreUnit(1.001, "ru-RU", 3)).toBe("coreFew");
    expect(coreGenitiveUnit(1.001, "ru-RU", 3)).toBe("coreGenitive");
    expect(coreUnit(1.004, "ru-RU", 2)).toBe("coreOne");
    expect(coreGenitiveUnit(1.004, "ru-RU", 2)).toBe("coreGenitive");
    expect(coreUnit(0.001, "ru-RU", "significant")).toBe("coreFew");
    expect(coreGenitiveUnit(0.001, "ru-RU", "significant")).toBe("coreGenitive");
    expect(coreUnit(1.005, "ru-RU")).toBe("coreFew");
    expect(coreGenitiveUnit(4.005, "ru-RU")).toBe("coreGenitive");
    expect(coreUnit(8.995, "ru-RU")).toBe("cores");
  });

  it("uses singular and plural English forms", () => {
    expect(coreUnit(0, "en-US")).toBe("cores");
    expect(coreUnit(1, "en-US")).toBe("coreOne");
    expect(coreUnit(2, "en-US")).toBe("cores");
    expect(coreUnit(1.5, "en-US")).toBe("cores");
  });
});
