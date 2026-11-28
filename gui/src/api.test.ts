// The game data the settings window reads at run time (api.ts loadGameFiles): in a browser (and here) the repo's copy,
// under Tauri what the Rust side reads from <root>/resource/base/data.
import { afterEach, expect, test, vi } from "vitest";

afterEach(() => { vi.resetModules(); vi.doUnmock("@tauri-apps/api/core"); vi.doUnmock("@tauri-apps/api/event"); });

test("without Tauri the repo's data folder answers: text files, folder listings and the URL of an image", async () => {
  const { loadGameFiles } = await import("./api");
  const files = await loadGameFiles();
  expect(JSON.parse(files.texts["gift_search.json"]).gifts.length).toBeGreaterThan(0);
  expect(files.texts["theme_packs.yaml"]).toContain("pack_ids");
  expect(files.folders["grace_icons"]).toContain("1.webp");
  expect(files.folders["gift_icons"].length).toBeGreaterThan(100);
  expect(files.url("grace_icons/1.webp")).toMatch(/grace_icons\/1\.webp$/);
});

test("under Tauri the Rust side's answer is used, and an image's URL is the asset protocol's URL of its file", async () => {
  const invoke = vi.fn().mockResolvedValue({
    dir: "C:/maalc/resource/base/data", texts: { "gift_search.json": "{}" }, folders: { gift_icons: ["9001.webp"] },
  });
  vi.doMock("@tauri-apps/api/core", () => ({
    invoke, isTauri: () => true, convertFileSrc: (p: string) => `asset://${p}`,
  }));
  const { loadGameFiles } = await import("./api");
  const files = await loadGameFiles();
  expect(invoke).toHaveBeenCalledWith("load_game_data", expect.objectContaining({ texts: expect.arrayContaining(["gift_search.json"]) }));
  expect(files.texts["gift_search.json"]).toBe("{}");
  expect(files.folders["gift_icons"]).toEqual(["9001.webp"]);
  expect(files.url("gift_icons/9001.webp")).toBe("asset://C:/maalc/resource/base/data/gift_icons/9001.webp");
});

test("a read that fails under Tauri reaches the caller with the reason", async () => {
  vi.doMock("@tauri-apps/api/core", () => ({ invoke: vi.fn().mockRejectedValue("no resource folder under <root>"), isTauri: () => true, convertFileSrc: String }));
  const { loadGameFiles } = await import("./api");
  await expect(loadGameFiles()).rejects.toBe("no resource folder under <root>");
});

test("onScheduled registers the Tauri scheduled event listener and resolves to its unlisten function (#933)", async () => {
  const stop = vi.fn();
  let emit!: () => void;
  let finishListen!: (fn: () => void) => void;
  const listen = vi.fn((_event: string, handler: () => void) => {
    emit = handler;
    return new Promise<() => void>((resolve) => { finishListen = resolve; });
  });
  vi.doMock("@tauri-apps/api/core", () => ({ isTauri: () => true, invoke: vi.fn(), convertFileSrc: String }));
  vi.doMock("@tauri-apps/api/event", () => ({ listen }));
  const { onScheduled } = await import("./api");
  const more = vi.fn();
  const ready = onScheduled(more);
  expect(listen).toHaveBeenCalledWith("scheduled", expect.any(Function));
  finishListen(stop);
  const unlisten = await ready;
  expect(unlisten).toBe(stop);
  emit();
  expect(more).toHaveBeenCalledTimes(1);
});

test("onScheduled outside Tauri resolves to a no-op without registering an event listener (#933)", async () => {
  const listen = vi.fn();
  vi.doMock("@tauri-apps/api/event", () => ({ listen }));
  const { onScheduled } = await import("./api");
  const ready = onScheduled(vi.fn());
  expect(ready).toBeInstanceOf(Promise);
  const unlisten = await ready;
  expect(listen).not.toHaveBeenCalled();
  expect(typeof unlisten).toBe("function");
  unlisten();
});
