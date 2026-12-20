// Measures sections at every screen size: content boxes must be on screen and clear of what they must not cover.
// Only what changed is re-measured: each section is fingerprinted (its markup, the CSS rules that reach it and what it
// must not cover, and the `watch` files), and a section that passed with the same fingerprint is skipped.
//   node fit.mjs config.json            changed and previously failing sections
//   node fit.mjs config.json --all      everything (before showing or shipping)
//   node fit.mjs config.json --only 3,4 just those stops
import { chromium } from 'playwright';
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { createHash } from 'node:crypto';

const args = process.argv.slice(2), all = args.includes('--all');
const only = args.includes('--only') ? args[args.indexOf('--only') + 1].split(',').map(Number) : null;
const cfg = JSON.parse(readFileSync(args[0]?.startsWith('--') ? 'config.json' : args[0] ?? 'config.json', 'utf8'));
const cacheFile = cfg.cache ?? 'fit-cache.json';
const cache = existsSync(cacheFile) ? JSON.parse(readFileSync(cacheFile, 'utf8')) : {};
const hash = (s) => createHash('sha1').update(s).digest('hex').slice(0, 12);
// Changes CSS and markup cannot show (layout scripts), and this checker's own rules.
const watched = hash([process.argv[1], ...(cfg.watch ?? [])].map((f) => readFileSync(f, 'utf8')).join('') + JSON.stringify([cfg.box, cfg.avoid, cfg.stops, cfg.bounds, cfg.balance]));
let skipped = 0, measured = 0;

// One fingerprint per content box on the page, in document order.
function prints({ box, avoid }) {
  const rules = [];
  const walk = (list, at) => { for (const r of list) { if (r.selectorText) rules.push([r.selectorText, at + r.cssText]); else if (r.cssRules) walk(r.cssRules, `${at}${r.conditionText ?? r.name ?? ''}{`); } };
  for (const sheet of document.styleSheets) walk(sheet.cssRules, '');
  const reach = (els) => rules.filter(([sel]) => {
    const plain = sel.replace(/::?(before|after|hover|focus-visible|focus|active|backdrop|-webkit-[\w-]+)/g, '') || '*';
    try { return els.some((el) => el.matches(plain)); } catch { return true; }
  }).map(([, css]) => css).join('');
  const tree = (el) => { const out = [el, ...el.querySelectorAll('*')]; for (let p = el.parentElement; p; p = p.parentElement) out.push(p); return out; };
  const markup = (el) => el.outerHTML.replace(/ (style|inert|tabindex|aria-current)(="[^"]*")?/g, '');
  const others = [...document.querySelectorAll(avoid)];
  const shared = others.map(markup).join('') + reach(others.flatMap(tree));
  return [...document.querySelectorAll(box)].map((el) => markup(el) + reach(tree(el)) + shared);
}

const sizes = cfg.sizes ?? [[360, 640], [375, 667], [393, 780], [414, 896], [768, 1024], [1280, 720], [1440, 900]];
const shots = cfg.shots ?? 'fit-shots';
mkdirSync(shots, { recursive: true });
const browser = await chromium.launch();
const failures = [];
for (const [width, height] of sizes) {
  const phone = width <= 800;
  const page = await browser.newPage({ viewport: { width, height }, isMobile: phone, hasTouch: phone });
  await page.goto(cfg.url);
  if (cfg.enter) { await page.click(cfg.enter, { timeout: 30000 }); await page.waitForTimeout(cfg.enterMs ?? 6000); }
  // With `stops` the page is staged (one screen per control); without, it scrolls and each box is its own stop.
  const count = await page.locator(cfg.stops || cfg.box).count();
  const now = (await page.evaluate(prints, cfg)).map((p) => hash(p + watched));
  const size = `${width}x${height}`, seenAt = (cache[size] ??= {});
  for (let i = 0; i < count; i++) {
    const last = seenAt[i];
    const same = last?.ok && last.count === count && last.boxes.every(([b, h]) => now[b] === h);
    if (only ? !only.includes(i) : !all && same) { skipped++; continue; }
    measured++;
    await page.locator(cfg.stops || cfg.box).nth(i).evaluate((el, staged) => (staged ? el.click() : el.scrollIntoView({ block: 'center', behavior: 'instant' })), !!cfg.stops);
    await page.waitForTimeout(cfg.settleMs ?? (cfg.stops ? 3200 : 500));
    const { bad, shown } = await page.evaluate(({ box, avoid, bounds: cfgBounds = avoid, balance = { skew: 0.08, tight: 8, loose: 0.35 }, stops }) => {
      if (!stops) balance = false;   // a scrolling page: space above and below is wherever the scroll rests
      const seen = (el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
      const name = (el) => el.getAttribute('aria-label') || el.querySelector('h1,h2,h3')?.textContent.trim().slice(0, 30) || el.className.toString().slice(0, 30);
      const out = [], shown = [];
      for (const [n, b] of [...document.querySelectorAll(box)].entries()) {
        if (!seen(b)) continue;
        shown.push(n);
        const r = b.getBoundingClientRect();
        // A scrolling page lets a box be taller than the screen; it must still not run off sideways.
        const over = Math.round(Math.max(r.right - innerWidth, -r.left, ...(stops ? [r.bottom - innerHeight, -r.top] : [])));
        if (over > 0) out.push(`${name(b)}: off screen by ${over}px`);
        for (const a of [...document.querySelectorAll(avoid)].filter((a) => seen(a) && !a.contains(b) && !b.contains(a))) {
          const s = a.getBoundingClientRect();
          const x = Math.min(r.right, s.right) - Math.max(r.left, s.left), y = Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top);
          if (x > 1 && y > 1) out.push(`${name(b)}: covers ${a.tagName.toLowerCase()}.${a.classList[0] ?? ''} by ${Math.round(y)}px`);
        }
        // Space use: the gaps to what bounds the box above and below (header, artwork, strips, the screen's edges).
        const bounds = [...document.querySelectorAll(cfgBounds)].filter((e) => e !== b && seen(e)).map((e) => e.getBoundingClientRect())
          .filter((s) => Math.min(r.right, s.right) - Math.max(r.left, s.left) > 1);
        const above = Math.round(r.top - Math.max(0, ...bounds.filter((s) => s.bottom <= r.top + 1).map((s) => s.bottom)));
        const below = Math.round(Math.min(innerHeight, ...bounds.filter((s) => s.top >= r.bottom - 1).map((s) => s.top)) - r.bottom);
        if (balance && over <= 0) {
          const gaps = `${above}px above, ${below}px below`;
          if (Math.abs(above - below) > balance.skew * innerHeight) out.push(`${name(b)}: off centre in its space (${gaps})`);
          else if (Math.min(above, below) < balance.tight) out.push(`${name(b)}: cramped (${gaps})`);
          else if (above + below > balance.loose * innerHeight) out.push(`${name(b)}: large empty space (${gaps})`);
        }
      }
      return { bad: out, shown };
    }, cfg);
    seenAt[i] = { ok: !bad.length, count, boxes: shown.map((n) => [n, now[n]]) };
    await page.screenshot({ path: `${shots}/${width}x${height}-${String(i).padStart(2, '0')}.png` });
    for (const m of bad) failures.push(`${width}x${height} stop ${i}: ${m}`);
  }
  await page.close();
  writeFileSync(cacheFile, JSON.stringify(cache));   // saved per size, so an interrupted run keeps its progress
  console.log(`${size} done: ${failures.filter((f) => f.startsWith(size)).join(' | ') || 'fits'}`);
}
await browser.close();
writeFileSync(cacheFile, JSON.stringify(cache));
console.log(failures.length ? failures.join('\n') : 'all checked sections fit');
console.log(`measured ${measured}, skipped ${skipped} unchanged`);
process.exit(failures.length ? 1 : 0);
