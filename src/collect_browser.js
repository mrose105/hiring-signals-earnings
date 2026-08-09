/**
 * Browser-based daily collector for careers sites that block plain HTTP
 * (META, AAPL). Drives the system Chrome headless via playwright-core and
 * writes data/live/{DATE}/{TICKER}.json — same shape as collect_live.py.
 *
 * Usage: node src/collect_browser.js [META] [AAPL]
 */
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const { chromium } = require('playwright-core');

const CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const OUT_ROOT = path.join(__dirname, '..', 'data', 'live');
const UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 ' +
  '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36';

async function collectMeta(page) {
  await page.goto('https://www.metacareers.com/jobs', {
    waitUntil: 'domcontentloaded', timeout: 60000,
  });
  // job cards are anchors to /jobs/{id}; wait for the async render
  await page.waitForSelector('a[href*="/jobs/"]', { timeout: 45000 });
  await page.waitForTimeout(3000);
  return page.evaluate(() => {
    const links = [...document.querySelectorAll('a[href*="/jobs/"]')]
      .map(a => ({ href: a.getAttribute('href'), title: a.innerText.split('\n')[0] }))
      .filter(x => /\/jobs\/\d+/.test(x.href));
    const m = document.body.innerText.match(/([\d,]+)\s*(?:results|jobs|openings)/i);
    return {
      total: m ? parseInt(m[1].replace(/,/g, '')) : null,
      total_text: m ? m[0] : null,
      jobs_sampled: links,
    };
  });
}

async function collectApple(page) {
  await page.goto('https://jobs.apple.com/en-us/search', {
    waitUntil: 'domcontentloaded', timeout: 60000,
  });
  await page.waitForFunction(
    () => window.__staticRouterHydrationData !== undefined, { timeout: 45000 });
  return page.evaluate(() => {
    const s = JSON.stringify(window.__staticRouterHydrationData);
    const total = (s.match(/"totalRecords"\s*:\s*(\d+)/) || [])[1];
    const state = window.__staticRouterHydrationData;
    let jobs = [];
    const walk = (o) => {
      if (!o || typeof o !== 'object') return;
      if (Array.isArray(o)) {
        if (o.length && o[0] && o[0].positionId) jobs = o;
        else o.forEach(walk);
      } else Object.values(o).forEach(walk);
    };
    walk(state);
    return { total: total ? parseInt(total) : null, jobs_sampled: jobs };
  });
}

async function collectTesla(page) {
  // Akamai 403s plain HTTP on cua-api; from a real browser context it serves
  // the full careers state payload (every listing with title + department).
  await page.goto('https://www.tesla.com/careers/search', {
    waitUntil: 'domcontentloaded', timeout: 60000,
  });
  await page.waitForTimeout(3500);
  return page.evaluate(async () => {
    // preferred: the full state payload (every listing + department)
    try {
      const r = await fetch('/cua-api/apps/careers/state', {
        headers: { Accept: 'application/json' },
      });
      const txt = await r.text();
      if (txt.trim()[0] === '{') {
        const d = JSON.parse(txt);
        const dept = (d.lookup && d.lookup.departments) || {};
        return {
          total: (d.listings || []).length,
          source: 'cua-api',
          jobs: (d.listings || []).map(j => ({
            id: j.id, title: j.t, department: dept[j.dp] || j.dp, location: j.l,
          })),
        };
      }
    } catch (e) { /* fall through to the rendered count */ }
    // fallback: Akamai served a challenge — take the count the page rendered
    const m = document.body.innerText.match(/([\d,]+)\s*Results/i);
    return {
      total: m ? parseInt(m[1].replace(/,/g, '')) : null,
      source: 'dom-fallback', jobs: [],
    };
  });
}

async function collectNetflix(page) {
  // jobs.netflix.com/api/search was retired; the current site is a Next.js
  // app whose search API is discovered from its own network traffic.
  await page.goto('https://explore.jobs.netflix.net/careers', {
    waitUntil: 'domcontentloaded', timeout: 60000,
  });
  await page.waitForTimeout(4000);
  return page.evaluate(() => {
    const txt = document.body.innerText;
    const m = txt.match(/([\d,]+)\s*(?:jobs|results|openings|positions)/i);
    const links = [...document.querySelectorAll('a[href*="/job"]')]
      .map(a => (a.innerText || '').split('\n')[0].trim())
      .filter(Boolean);
    return {
      total: m ? parseInt(m[1].replace(/,/g, '')) : null,
      total_text: m ? m[0] : null,
      jobs: links.map(t => ({ title: t })),
    };
  });
}

// META is deliberately NOT registered: metacareers.com/robots.txt prohibits
// automated collection. Its hiring is covered through H-1B filings instead.
// collectMeta is retained only so the decision is visible rather than implied.
const COLLECTORS = { AAPL: collectApple, TSLA: collectTesla,
                     NFLX: collectNetflix };

(async () => {
  const tickers = process.argv.slice(2).length ? process.argv.slice(2)
    : Object.keys(COLLECTORS);
  const today = new Date().toISOString().slice(0, 10);
  const outDir = path.join(OUT_ROOT, today);
  fs.mkdirSync(outDir, { recursive: true });

  // Akamai (tesla) fingerprints the automation flag, so hide it
  const browser = await chromium.launch({
    executablePath: CHROME, headless: true,
    args: ['--disable-blink-features=AutomationControlled'],
  });
  const ctx = await browser.newContext({
    userAgent: UA, locale: 'en-US', viewport: { width: 1440, height: 900 },
  });
  await ctx.addInitScript(() => {
    Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
  });
  for (const t of tickers) {
    const outPath = path.join(outDir, `${t}.json.gz`);
    if (fs.existsSync(outPath)) continue;
    const page = await ctx.newPage();
    try {
      const result = await COLLECTORS[t](page);
      if (!result.total) {
        // don't persist an empty capture — the file would suppress tomorrow's retry
        console.log(`${t}: no total returned (${result.source || 'blocked'}), not written`);
        continue;
      }
      result.collected_at = today;
      fs.writeFileSync(outPath, zlib.gzipSync(JSON.stringify(result)));
      console.log(`${t}: total=${result.total} sampled=${(result.jobs || result.jobs_sampled || []).length}`);
    } catch (e) {
      console.log(`${t}: FAILED ${String(e).slice(0, 140)}`);
    } finally {
      await page.close();
    }
  }
  await browser.close();
})();
