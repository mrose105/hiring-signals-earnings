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

const COLLECTORS = { META: collectMeta, AAPL: collectApple };

(async () => {
  const tickers = process.argv.slice(2).length ? process.argv.slice(2)
    : Object.keys(COLLECTORS);
  const today = new Date().toISOString().slice(0, 10);
  const outDir = path.join(OUT_ROOT, today);
  fs.mkdirSync(outDir, { recursive: true });

  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-US' });
  for (const t of tickers) {
    const outPath = path.join(outDir, `${t}.json.gz`);
    if (fs.existsSync(outPath)) continue;
    const page = await ctx.newPage();
    try {
      const result = await COLLECTORS[t](page);
      result.collected_at = today;
      fs.writeFileSync(outPath, zlib.gzipSync(JSON.stringify(result)));
      console.log(`${t}: total=${result.total} sampled=${(result.jobs_sampled || []).length}`);
    } catch (e) {
      console.log(`${t}: FAILED ${String(e).slice(0, 140)}`);
    } finally {
      await page.close();
    }
  }
  await browser.close();
})();
