// Renders the README's overview picture and the social preview, in light and dark:
//   node docs/images/render.js     (from the repository root; needs Playwright)
const { chromium } = require("playwright");
const path = require("path");
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 800 }, deviceScaleFactor: 1.5 });
  const file = "file://" + path.join(__dirname, "how-it-works.html");
  for (const theme of ["light", "dark"]) {
    await page.goto(file + (theme === "dark" ? "#dark" : ""));
    await page.evaluate((t) => document.documentElement.classList.toggle("dark", t === "dark"), theme);
    await page.evaluate(() => document.fonts.ready);
    const h = await page.evaluate(() => document.body.scrollHeight);
    await page.setViewportSize({ width: 1400, height: h });
    await page.screenshot({ path: path.join(__dirname, `how-it-works-${theme}.png`) });
  }
  const social = await browser.newPage({ viewport: { width: 1280, height: 640 }, deviceScaleFactor: 1 });
  await social.goto("file://" + path.join(__dirname, "..", "brand", "social-preview.html"));
  await social.evaluate(() => document.fonts.ready);
  await social.screenshot({ path: path.join(__dirname, "..", "brand", "social-preview.png") });
  await browser.close();
})();
