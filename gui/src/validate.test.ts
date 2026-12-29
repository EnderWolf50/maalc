// Runs tests/settings_cases.json, which tests/test_settings.py runs against agent/settings.py too.
import { describe, expect, test } from "vitest";
import themePacksYaml from "../../assets/resource/base/data/theme_packs.yaml?raw";
import {
  MIGRATIONS, OLDEST_VERSION, SKILL_SWAPS, VERSION, cleanGiftList, newSections, newSettings, newTeam, parseSettings,
  parseThemePacks, schema, skillPlan, type GiftList, type Settings,
} from "./model";
import { GIFT_BY_ID } from "./giftCatalog";
import { TEXT } from "./i18n";
import { applyEdits, cases, olderFile, v21File, type Edit } from "./settingsCases";
import { pyRepr, sayProblem, validate } from "./validate";

describe("tests/settings_cases.json", () => {
  test("valid file passes", () => expect(validate(cases.valid)).toEqual([]));

  // Not task_start's: the agent checks those at a task's start (tests/test_task_options.py), so a team deleted
  // stops only the task that names it (#813).
  for (const c of cases.cases as { name: string; edits: Edit[]; schema?: string[]; cross?: string[] }[]) {
    test(c.name, () => {
      const problems = validate(applyEdits(cases.valid, c.edits));
      if (c.cross) {
        expect(problems.map((p) => p.text)).toEqual(c.cross);
      } else {
        const paths = new Set(problems.map((p) => p.text.split(": ")[0]));
        for (const s of c.schema!) expect(paths).toContain(s);
        for (const p of paths) expect(c.schema!.some((s) => p === s || p.startsWith(s + "/"))).toBe(true);
      }
    });
  }
});

/** A file with every problem the cross checks know, once each. */
function everyProblem(): Settings {
  const s = structuredClone(cases.valid) as unknown as Settings;
  const team = (id: string, name: string, slot: number) => ({ ...newTeam(slot, name), id });
  s.teams = [team("a", "Ta", 1), team("b", "Tb", 1), team("a", "Tc", 3), team("d", "Td", 4), team("e", "Te", 5)];
  s.team_queue = ["a", "b", "b", "x", "d"]; // x no team; b twice and e left out are fine (#954)
  s.teams[0].deployment_order = { plan: "gone" };
  s.teams[0].skill_replacement.sinners = [
    { sinner: "Yi Sang", target: { s1: 4, s2: 1, s3: 1 }, s1_s3_first: true },
    { sinner: "Yi Sang", target: { s1: 2, s2: 4, s3: 0 }, s1_s3_first: true },
    { sinner: "Faust", target: { s1: 1, s2: 1, s3: 1 }, s1_s3_first: true },
  ];
  s.starlight_plans = [{ ...s.starlight_plans[0], id: "s1", name: "Same" }, { ...s.starlight_plans[0], id: "s1", name: "Same" }];
  s.gift_lists = [{ ...s.gift_lists[0], want: [9780], keep: [9780] }];
  s.event_overrides = [{ question: "Q", option: "a" }, { question: "Q", option: "b" }];
  s.trial_risk_overrides = [{ trial: "Growth I", risk: 1 }, { trial: "Growth I", risk: 2 }];
  s.tasks = [{ id: "ClaimMail", enabled: true }, { id: "ClaimMail", enabled: false }];
  const schedule = { id: "s1", days: ["mon"], time: "05:10", wake: true };
  s.schedules = [schedule, { ...schedule, time: "21:00" }];
  return s;
}

describe("what the editor says of a problem", () => {
  const keys = (Object.keys(TEXT.zh_tw) as (keyof typeof TEXT.zh_tw)[]).filter((k) => k.startsWith("problem."));
  const problems = validate(everyProblem());

  test("every kind of problem the checks find has words of its own", () => {
    expect(new Set(problems.map((p) => p.say.key))).toEqual(new Set(keys.filter((k) => k !== "problem.schema")));
  });

  test.each(["zh_tw", "en_us"] as const)("in %s, every placeholder is filled and no settings path shows", (lang) => {
    for (const p of [...problems, ...validate({ ...cases.valid, version: "x" })]) {
      const said = sayProblem(p, lang);
      expect(said).not.toMatch(/\{\w+\}/);
      if (p.say.key !== "problem.schema") expect(said).not.toMatch(/\w\/\w/);
    }
  });

  test("two teams on one TEAMS slot are named, with the way out", () => {
    const p = problems.find((x) => x.say.key === "problem.slot")!;
    expect(sayProblem(p, "zh_tw")).toBe("隊伍「Ta」、「Tb」都在隊伍佇列裡，也都用 TEAMS #1：改其中一支的遊戲內隊伍欄位，或把一支移出佇列。");
    expect(sayProblem(p, "en_us")).toBe('Teams "Ta", "Tb" are all in the team queue and all use TEAMS #1. Give one another slot, or take one out of the queue.');
  });

  test("the team queue's problem names the id and sends the user to its row, every row that has it marked", () => {
    const said = problems.filter((x) => x.say.key === "problem.queueExtra").map((p) => [sayProblem(p, "zh_tw"), sayProblem(p, "en_us")]);
    expect(said).toEqual([["隊伍佇列裡的 id「x」不是任何一支隊伍的：在「執行」分頁鏡牢的隊伍佇列按那一列的 ✕ 移出。",
      'The team queue lists the id "x", which no team has. In the team queue of Mirror Dungeon in the Run tab, press ✕ on its row.']]);
    const twice = validate({ ...cases.valid, team_queue: ["x", "a", "x"] });
    expect(twice.map((p) => p.paths)).toEqual([["team_queue/0", "team_queue/2"]]);
  });

  test("a gift is said by its name", () => {
    const p = problems.find((x) => x.say.key === "problem.wantKeep")!;
    expect(sayProblem(p, "en_us")).toContain(GIFT_BY_ID.get(9780)!.en);
  });
});

test("pyRepr matches Python repr", () => {
  expect(pyRepr("a")).toBe("'a'");
  expect(pyRepr("Don't")).toBe(`"Don't"`);
  expect(pyRepr(`'"`)).toBe(`'\\'"'`);
  expect(pyRepr("a\\b")).toBe("'a\\\\b'");
});

test("a new file is valid without a team (#364: only MirrorDungeon asks for one), and with new teams", () => {
  const s = newSettings();
  expect(validate(s)).toEqual([]);
  s.teams.push(newTeam(1, "隊伍 1"), newTeam(2, "隊伍 2"));
  s.team_queue.push(...s.teams.map((x) => x.id));
  expect(validate(s)).toEqual([]);
  expect(s.teams.map((x) => x.game_team)).toEqual([1, 2]);
});

test("a new file lists every task once, all ticked, in the user's order (#874)", () => {
  expect(newSettings().tasks).toEqual([
    "ExpLuxcavation", "ThreadLuxcavation", "ClaimMail", "ChargeEnkephalin", "AssembleModules", "ClaimPassMissions", "MirrorDungeon",
  ].map((id) => ({ id, enabled: true })));
});

test("parseSettings refuses a newer version", () => {
  expect(() => parseSettings(JSON.stringify({ version: VERSION + 1 }))).toThrow("newer");
});

type MigrateCase = { name: string; edits: Edit[]; gives?: Edit[]; schema?: string[] };
describe.each([20, 22, 23, 24, 25] as const)("tests/settings_cases.json migrate_v%i: the file as the current version has it: the sections version 23 added (#813), the queue as version 24 has it (#954), the device the emulator (#939), the PC game language English (#1012)", (version) => {
  for (const c of cases[`migrate_v${version}`] as MigrateCase[]) {
    test(c.name, () => {
      const old = olderFile(version, c.edits);
      const { data, old: read } = parseSettings(JSON.stringify(old));
      expect(read).toEqual({ version, data: old });
      if (c.schema) {
        // a value broken by hand stays, for the check to name it
        expect(new Set(validate(data).map((p) => p.text.split(": ")[0]))).toEqual(new Set(c.schema));
        return;
      }
      expect(data).toEqual(parseSettings(JSON.stringify(applyEdits(cases.valid, c.gives!))).data); // gift lists cleaned too
      expect(validate(data)).toEqual([]);
    });
  }
});

test("a current file needs no migration and has no old file", () => {
  expect(parseSettings(JSON.stringify(cases.valid)).old).toBeNull();
});

test("the sections version 23 added are what a new file has, as the shared valid file has them", () => {
  // the agent's migration fills them from the schema (tests/test_settings.py), the GUI's from newSections: both give valid
  const added = Object.fromEntries(cases.added_v23.map((k) => [k, (cases.valid as Record<string, unknown>)[k]]));
  expect(newSections()).toEqual(added);
  expect(Object.fromEntries(cases.added_v23.map((k) => [k, (newSettings() as unknown as Record<string, unknown>)[k]]))).toEqual(added);
});

describe("tests/settings_cases.json migrate_v21: a version 21 file reads with the queue in the order of teams (#803), on to the current version", () => {
  const added = Object.fromEntries(cases.added_v23.map((k) => [k, (cases.valid as Record<string, unknown>)[k]]));
  for (const c of cases.migrate_v21 as { name: string; edits: Edit[]; team_queue: string[] }[]) {
    test(c.name, () => {
      const old = v21File(c.edits);
      const { data, old: read } = parseSettings(JSON.stringify(old));
      const { gift_lists: _, ...rest } = data;
      const { gift_lists: __, ...was } = old;
      const teams = (was.teams as { enabled?: boolean }[]).map(({ enabled: ___, ...team }) => team);
      const device = Object.fromEntries(cases.added_v25.map((k) => [k, (cases.valid as Record<string, unknown>)[k]]));
      expect([rest, read]).toEqual([{ ...was, version: VERSION, teams, team_queue: c.team_queue, ...added, ...device }, { version: 21, data: old }]);
    });
  }
});

test.each(cases.too_old)("parseSettings refuses version $version as too old, in the agent's words (tests/settings_cases.json too_old)", ({ version, error }) => {
  expect(() => parseSettings(JSON.stringify({ ...cases.valid, version }))).toThrow(new Error(error));
});

test("every version from the oldest has its migration", () => {
  expect(Object.keys(MIGRATIONS).map(Number)).toEqual(Array.from({ length: VERSION - OLDEST_VERSION }, (_, i) => OLDEST_VERSION + i));
});

/** A team's skill replacement as a new team has it: no sinner listed, so every deck stays 3/2/1; ID Skill Search off, paid in Cost. */
const DEFAULT_SKILLS = cases.skill_replacement_default;

test("a new team lists no sinner to replace (#454), and the swaps are data/shop.yaml's three", () => {
  expect(newTeam(1, "隊伍 1").skill_replacement).toEqual(DEFAULT_SKILLS);
  expect(newTeam(1, "a").skill_replacement.sinners).not.toBe(newTeam(2, "b").skill_replacement.sinners);
  expect(schema.$defs.skill_sinner.properties.s1_s3_first.default).toBe(true);
  expect(SKILL_SWAPS).toEqual({
    s1_s3: { from: 1, to: 3, shop: 120, id_search: { cost: 240, starlight: 75 } },
    s2_s3: { from: 2, to: 3, shop: 75, id_search: { cost: 150, starlight: 50 } },
    s1_s2: { from: 1, to: 2, shop: 45, id_search: { cost: 90, starlight: 25 } },
  });
});

describe("a skill target (#264's rule: a swap a→b counts only while skill a is above its target and skill b below it)", () => {
  const t = (s1: number, s2: number, s3: number) => ({ s1, s2, s3 });
  test("3/2/1 is the game's deck: nothing to do", () => {
    expect(skillPlan(t(3, 2, 1))).toEqual({ untouched: true, faults: [], need: [] });
  });
  test.each([
    [t(2, 2, 2), [{ key: "s1_s3", n: 1 }]],
    [t(2, 3, 1), [{ key: "s1_s2", n: 1 }]],
    [t(3, 0, 3), [{ key: "s2_s3", n: 2 }]],
    // S2 above 2: S1→S2 for S2, S1→S3 for S3
    [t(1, 3, 2), [{ key: "s1_s2", n: 1 }, { key: "s1_s3", n: 1 }]],
    [t(0, 5, 1), [{ key: "s1_s2", n: 3 }]],
    // S2 at 2 or below: S2→S3 for S2, S1→S3 for S1
    [t(2, 1, 3), [{ key: "s2_s3", n: 1 }, { key: "s1_s3", n: 1 }]],
    [t(0, 0, 6), [{ key: "s2_s3", n: 2 }, { key: "s1_s3", n: 3 }]],
  ])("%o needs %o", (target, need) => {
    expect(skillPlan(target)).toEqual({ untouched: false, faults: [], need });
  });
  test.each([
    [t(3, 2, 2), ["total"]],
    [t(4, 1, 1), ["s1"]],
    [t(3, 3, 0), ["s3"]],
    [t(5, 2, 0), ["total", "s1", "s3"]],
    // the schema rejects these; a hand-edited file still opens in the editor with them
    [t(3, -1, 4), ["range"]],
    [t(2.5, 2, 1.5), ["range"]],
  ])("%o cannot be reached: %o, and needs no swap", (target, faults) => {
    expect(skillPlan(target)).toEqual({ untouched: false, faults, need: [] });
  });
});

describe("cleanGiftList (tests/settings_cases.json clean_gift_list)", () => {
  type CleanCase = {
    name: string; list: { want: number[]; keep: number[]; gorder: Record<string, number[]> }; want: number[]; keep: number[];
    dropped: number; gorder_head: Record<string, number[]>; gorder_size: Record<string, number>;
  };
  for (const c of cases.clean_gift_list as unknown as CleanCase[]) {
    test(c.name, () => {
      const base: GiftList = { id: "x", name: "x", order: [], fusion_condition: "any", ...c.list };
      const { list, dropped } = cleanGiftList(base);
      expect([list.want, list.keep, dropped]).toEqual([c.want, c.keep, c.dropped]);
      expect(Object.keys(list.gorder)).toHaveLength(11);
      for (const [k, head] of Object.entries(c.gorder_head)) expect(list.gorder[k].slice(0, head.length)).toEqual(head);
      for (const [k, size] of Object.entries(c.gorder_size)) expect(list.gorder[k]).toHaveLength(size);
    });
  }
});

test("parseThemePacks reads the season's data file", () => {
  const data = parseThemePacks(themePacksYaml);
  expect(data.packs["Walpurgis Night: Hatred and Despair"]).toEqual({ N: [3, 4], H: [3, 4] });
  // the BokGak re-runs are packs of their own, on HARD floors 4-5 and INFINITY, weighed as their originals
  expect(data.packs["Miracle in District 20 BokGak"]).toEqual({ H: [4, 5], I: true });
  expect(data.packs["Chachihu"]).toEqual({ X: true }); // #387: an EXTREME-only pack
  expect(data.default_plan.weights["Timekilling Time BokGak"]).toBe(data.default_plan.weights["Timekilling Time"]);
  // #240: AALC's weights, threshold 0, unlisted 0.
  expect(data.default_plan).toMatchObject({ threshold: 0, unlisted: 0, event_packs: "weight" });
  expect(data.default_plan.weights["The B.E."]).toBe(10);
  expect(Object.keys(data.default_plan.weights).every((p) => p in data.packs)).toBe(true);
  expect(data.pack_ids["The B.E."]).toBe(3001); // #306: every listed pack has an id
  expect(Object.keys(data.packs).every((p) => p in data.pack_ids)).toBe(true);
  expect(parseThemePacks("")).toEqual({ packs: {}, pack_ids: {}, default_plan: { weights: {}, threshold: 0, unlisted: 0, event_packs: "weight" } });
});

test("loading keeps the task list as the file has it: a task it leaves out stays out (#874)", () => {
  const tasks = [{ id: "MirrorDungeon", enabled: false }, { id: "ClaimMail", enabled: true }, { id: "Gone", enabled: true }];
  const { data, old } = parseSettings(JSON.stringify(applyEdits(cases.valid, [{ set: "tasks", value: tasks }])));
  expect(old).toBeNull();
  expect(data.tasks).toEqual(tasks); // the schema check names the one it does not know
  // a task list broken by hand stays, for the check to name it
  expect(parseSettings(JSON.stringify(applyEdits(cases.valid, [{ set: "tasks", value: "x" }]))).data.tasks).toBe("x");
});

test("loading leaves a gift list with a wrong shape to the schema check", () => {
  const file = structuredClone(cases.valid) as unknown as { gift_lists: Record<string, unknown>[] };
  file.gift_lists[0].want = ["x"];
  file.gift_lists[0].gorder = [];
  const { data, unknown } = parseSettings(JSON.stringify(file));
  expect(unknown).toBe(0);
  expect(validate(data).map((p) => p.text.split(": ")[0]).sort()).toEqual(["gift_lists/0/gorder", "gift_lists/0/want/0"]);
});

test("loading drops gift ids no data file has, fills gorder and counts them", () => {
  const file = structuredClone(cases.valid) as unknown as { gift_lists: { want: number[]; keep: number[]; gorder: Record<string, number[]> }[] };
  file.gift_lists[0].want = [9053, 424242];
  file.gift_lists[0].keep = [9071, 5];
  const { data, old, unknown } = parseSettings(JSON.stringify(file));
  expect(old).toBeNull();
  expect(unknown).toBe(2);
  expect([data.gift_lists[0].want, data.gift_lists[0].keep]).toEqual([[9053], [9071]]);
  expect(Object.keys(data.gift_lists[0].gorder)).toHaveLength(11); // a keyword the file lacks gets the default order
  expect(validate(data)).toEqual([]);
});

test("loading leaves ids below 1 and repeated ids to the schema check", () => {
  const file = structuredClone(cases.valid) as unknown as { gift_lists: { want: number[]; keep: number[]; gorder: Record<string, number[]> }[] };
  file.gift_lists[0].want = [9053, 0];
  file.gift_lists[0].keep = [424242, 424242];
  file.gift_lists[0].gorder = { Burn: [-3] };
  const { data, unknown } = parseSettings(JSON.stringify(file));
  expect(unknown).toBe(0);
  expect(validate(data).map((p) => p.text.split(": ")[0]).sort()).toEqual(["gift_lists/0/gorder/Burn/0", "gift_lists/0/keep", "gift_lists/0/want/1"]);
});
