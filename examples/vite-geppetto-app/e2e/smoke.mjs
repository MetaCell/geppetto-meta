#!/usr/bin/env node
/*
 * Smoke test for the DICOM viewer example — exercises the main code paths that actually touch
 * @metacell/ami (volume loading, continuous-LUT overlay, solo-mode, segmentation/label-map mode,
 * wheel-scrub, WebGL context-loss recovery) and fails on any console/page error.
 *
 * Run this whenever ami gets upgraded (or any dicom-viewer change lands) to catch a regression
 * before it reaches real usage — this is the automated version of the manual click-through used
 * to validate the ami 1.0.0-preview.0 npm migration.
 *
 * Setup (one-time): yarn install && npx playwright install chromium
 * Usage: start the dev server (`yarn dev`), then in another shell: yarn e2e
 *        Override the URL with BASE_URL=http://localhost:5174 yarn e2e
 */
import { chromium } from "playwright";

const BASE_URL = process.env.BASE_URL ?? "http://localhost:5173";
const HEADLESS = process.env.HEADED !== "1";

let failed = false;
const fail = (msg) => {
  failed = true;
  console.error(`✗ ${msg}`);
};
const ok = (msg) => console.log(`✓ ${msg}`);

async function waitForVolumeLoad(page, timeout = 30000) {
  await page.waitForFunction(
    () => !document.body.innerText.includes("Loading") && !document.body.innerText.includes("Decoding"),
    { timeout },
  );
}

async function main() {
  const browser = await chromium.launch({ headless: HEADLESS, args: ["--no-sandbox"] });
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });

  const errors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(`[console.error] ${msg.text()}`);
  });
  page.on("pageerror", (err) => errors.push(`[pageerror] ${err.message}`));
  // Drains errors collected since the last check and reports them against the given phase.
  const checkErrors = (phase) => {
    if (errors.length === 0) {
      ok(`${phase}: no console/page errors`);
      return;
    }
    fail(`${phase}: ${errors.length} console/page error(s)`);
    errors.splice(0).forEach((e) => console.error(`    ${e}`));
  };

  try {
    await page.goto(BASE_URL, { waitUntil: "load", timeout: 30000 });
    await page.waitForTimeout(500);
    await page.getByText("DICOM viewer").click();
    await waitForVolumeLoad(page);
    await page.waitForTimeout(500);
    checkErrors("base volume load (quad_view)");

    // Self-overlay continuous-LUT layer.
    await page.locator('[title*="self-overlay"]').first().click();
    await page.waitForTimeout(1500);
    checkErrors("self-overlay layer (continuous LUT)");
    await page.locator('[title*="self-overlay"]').first().click(); // toggle off
    await page.waitForTimeout(300);

    // dual_row_view (solo-mode) + sync + wheel-scrub.
    await page.locator('[title*="dual_row_view"]').first().click();
    await page.waitForFunction(
      () => !document.body.innerText.includes("Loading top-row layer"),
      { timeout: 30000 },
    );
    await page.waitForTimeout(500);
    checkErrors("dual_row_view / solo-mode load");

    await page.locator('[title*="Sync each top-row"]').first().click();
    await page.waitForTimeout(500);
    await page.mouse.move(400, 670);
    for (let i = 0; i < 10; i++) {
      await page.mouse.wheel(0, 20);
      await page.waitForTimeout(30);
    }
    await page.waitForTimeout(500);
    checkErrors("solo-mode sync + wheel-scrub");

    await page.locator('[title*="dual_row_view"]').first().click(); // back to quad_view
    await page.waitForTimeout(300);

    // Segmentation / label-map mode — this is the path that was fully broken (uTextureLUT bug)
    // until it got its first real exercise; loads its own independent volume copy, give it time.
    await page.locator('[title*="intensity-banded labels"]').first().click();
    await page.waitForTimeout(8000);
    checkErrors("segmentation/label-map mode");
    await page.locator('[title*="intensity-banded labels"]').first().click(); // toggle off
    await page.waitForTimeout(300);

    // WebGL context-loss recovery.
    const sentinel = await page.evaluate(() => {
      window.__smokeSentinel = `alive-${Math.random()}`;
      const canvas = document.querySelector("canvas");
      const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
      const ext = gl.getExtension("WEBGL_lose_context");
      if (!ext) return { supported: false };
      window.__smokeLossExt = ext;
      ext.loseContext();
      return { supported: true, isLost: gl.isContextLost(), value: window.__smokeSentinel };
    });
    if (!sentinel.supported) {
      console.log("… WEBGL_lose_context not supported in this browser, skipping context-loss check");
    } else {
      await page.waitForTimeout(500);
      await page.evaluate(() => window.__smokeLossExt.restoreContext());
      await page.waitForTimeout(1500);
      const after = await page.evaluate(() => ({
        sentinel: window.__smokeSentinel,
        canvasCount: document.querySelectorAll("canvas").length,
      }));
      if (after.sentinel !== sentinel.value || after.canvasCount !== 1) {
        fail("context-loss recovery: page reloaded instead of recovering in place");
      } else {
        ok("context-loss recovery: same page, same canvas, survived loss/restore");
      }
      checkErrors("WebGL context-loss recovery");
    }
  } catch (err) {
    fail(`unexpected script error: ${err.message}`);
  } finally {
    await browser.close();
  }

  console.log(failed ? "\nFAILED" : "\nPASSED");
  process.exit(failed ? 1 : 0);
}

main();
