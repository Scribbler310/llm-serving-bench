// Screenshots of the live portfolio site for Phase 9, with the measurements used to check findings.
//   node agentbench/phase9_shots.js clean
//   node agentbench/phase9_shots.js planted     the same views with one problem each, added in this browser only
// PLAYWRIGHT is the folder of an installed playwright package; Chrome is the installed one.
const fs = require('fs')
const path = require('path')
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright')
const planted = process.argv[2] === 'planted'
const out = path.join(__dirname, '..', 'results', 'raw', 'phase9', planted ? 'planted' : 'clean')
const VIEWS = JSON.parse(fs.readFileSync(path.join(__dirname, 'phase9_views.json'), 'utf8'))
const SIZES = { desktop: { width: 1440, height: 900, scale: 1 }, mobile: { width: 390, height: 844, scale: 2 } }

// Text, position, colours and font size of what is on screen.
const measure = () => {
  const inView = (r) => r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight
  const items = [...document.querySelectorAll('h1,h2,h3,h4,p,a,button,li,img,article,input,nav')].flatMap((e) => {
    const r = e.getBoundingClientRect()
    if (!inView(r)) return []
    const s = getComputedStyle(e)
    return [{ tag: e.tagName.toLowerCase(), text: (e.innerText || e.getAttribute('aria-label') || '').slice(0, 70), x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height), color: s.color, background: s.backgroundColor, size: s.fontSize, line: s.lineHeight }]
  })
  return { scrollWidth: document.documentElement.scrollWidth, width: innerWidth, items }
}

;(async () => {
  fs.mkdirSync(out, { recursive: true })
  const browser = await chromium.launch({ channel: 'chrome' })
  for (const [size, v] of Object.entries(SIZES)) {
    const page = await browser.newPage({ viewport: { width: v.width, height: v.height }, deviceScaleFactor: v.scale, reducedMotion: 'reduce', bypassCSP: true })
    await page.goto('https://adithyabalaji.art/', { waitUntil: 'networkidle' })
    for (const view of VIEWS) {
      const style = planted ? await page.addStyleTag({ content: view.css[size] }) : null
      await page.evaluate(([sel, off]) => {
        const e = document.querySelector(sel)
        window.scrollTo({ top: e.getBoundingClientRect().top + scrollY - off, behavior: 'instant' })
      }, [view.selector, view.offset[size]])
      await page.waitForTimeout(900)
      await page.screenshot({ path: path.join(out, `${view.name}-${size}.png`) })
      fs.writeFileSync(path.join(out, `${view.name}-${size}.json`), JSON.stringify(await page.evaluate(measure), null, 1))
      if (style) await style.evaluate((e) => e.remove())
    }
    await page.close()
  }
  await browser.close()
})()
