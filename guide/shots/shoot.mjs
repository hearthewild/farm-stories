// Takes the user guide's screenshots (guide/docs/img/*.jpg) from a fresh demo farm, so they match the app as it is
// now: run before each release (guide/README.md). It builds the demo farm in a temporary folder, starts its own engine
// and the desktop app's page, and gives the computer a made-up name: nothing real is pictured.
//
//   cd guide/shots && npm install && npx playwright install chromium   (once)
//   npm run shots                       all of them
//   npm run shots -- home approvals     only those whose name starts so
//
// PYTHON: the engine's Python (default engine/.venv/bin/python, else python3).
import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, mkdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'
import { SHOTS } from './shots.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '../..')
const out = join(root, 'guide/docs/img')
const only = process.argv.slice(2)
const ENGINE_PORT = 8833, APP_PORT = 5191   // the engine lets the app's page in from 5191 only (sync.py DESKTOP_ORIGINS)
const py = process.env.PYTHON || (existsSync(join(root, 'engine/.venv/bin/python')) ? join(root, 'engine/.venv/bin/python') : 'python3')

const tmp = mkdtempSync(join(tmpdir(), 'fs-guide-'))
const kids = []
const stop = () => { for (const k of kids) { try { k.kill() } catch { /* gone */ } } try { rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 }) } catch { /* the OS tidies its temp folder */ } }
process.on('exit', stop)
process.on('SIGINT', () => process.exit(130))

function run(cmd, args, opts = {}) {
  return new Promise((ok, no) => {
    const p = spawn(cmd, args, { stdio: ['ignore', 'pipe', 'pipe'], ...opts })
    let err = ''
    p.stderr.on('data', (d) => { err += d })
    p.on('exit', (c) => (c === 0 ? ok() : no(new Error(`${cmd} ${args.join(' ')}: ${err.slice(-400)}`))))
  })
}

/** Starts a long-running program and waits for a line matching `ready`; returns that match. */
function start(cmd, args, ready, opts = {}) {
  return new Promise((ok, no) => {
    const p = spawn(cmd, args, { stdio: ['ignore', 'pipe', 'pipe'], ...opts })
    kids.push(p)
    let seen = ''
    const look = (d) => {
      seen += d
      const m = seen.match(ready)
      if (m) ok(m)
    }
    p.stdout.on('data', look)
    p.stderr.on('data', look)
    p.on('exit', (c) => no(new Error(`${cmd} stopped (${c}): ${seen.slice(-600)}`)))
    setTimeout(() => no(new Error(`${cmd} did not start: ${seen.slice(-600)}`)), 90000)
  })
}

const farm = join(tmp, 'demo.gpkg')
console.log('Making the demo farm…')
await run(py, ['-m', 'farmstories', 'demo', farm], { cwd: join(root, 'engine') })
const env = { ...process.env, FARMSTORIES_KEYDIR: join(tmp, 'keys'), FARMSTORIES_COMPUTER_NAME: 'Farm office computer' }
const m = await start(py, ['-u', '-m', 'farmstories', 'serve', farm, '--host', '127.0.0.1', '--port', String(ENGINE_PORT)],
  /Pairing code:\s+(\S+)/, { cwd: join(root, 'engine'), env })
const code = m[1]
const engine = `http://127.0.0.1:${ENGINE_PORT}`
const up = (host) => fetch(`http://${host}:${APP_PORT}/`).then((r) => r.ok, () => false)
let appHost = '127.0.0.1'
if (await up('localhost')) appHost = 'localhost'
else if (!(await up('127.0.0.1'))) {      // a developer's own `npx vite --port 5191` is used as it is
  await start('npx', ['vite', '--port', String(APP_PORT), '--strictPort', '--host', '127.0.0.1'], /Local:|ready in/,
    { cwd: join(root, 'app') })
}
console.log('Engine and app page running.')

/** Asks the demo engine as a device would: for setting up what a shot needs (a worker's phone, entries waiting). */
async function ask(path, body, device) {
  const h = { 'X-Farm-Code': code, 'Content-Type': 'application/json' }
  if (device) Object.assign(h, { 'X-Device': device.id, 'X-Device-Kind': 'phone', 'X-Device-Name': encodeURIComponent(device.name) })
  const r = await fetch(engine + path, { method: body === undefined ? 'GET' : 'POST', headers: h, body: body === undefined ? undefined : JSON.stringify(body) })
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`)
  return r.json()
}

const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 1280, height: 820 }, deviceScaleFactor: 2, colorScheme: 'light', locale: 'en-IN', timezoneId: 'Asia/Kolkata' })
await ctx.addInitScript(([address, code]) => {
  localStorage.setItem('farmstories.settings', JSON.stringify({ address, code }))
}, [engine, code])
const page = await ctx.newPage()
const still = () => page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important} .reveal{opacity:1!important;transform:none!important}' })
mkdirSync(out, { recursive: true })

const tools = {
  page, ask,
  /** Opens one of the app's pages by its name in the sidebar ("Money and bills"). */
  async open(name) {
    await page.locator(`[title^="${name} "], [aria-label^="${name} "]`).first().click()
    await page.waitForLoadState('load')
    await page.waitForTimeout(2200)
  },
  async click(text) {
    await page.getByRole('button', { name: text }).or(page.getByText(text, { exact: true })).first().click()
    await page.waitForTimeout(700)
  },
}

let n = 0
for (const s of SHOTS) {
  if (only.length && !only.some((o) => s.name.startsWith(o))) continue
  await page.goto(`http://${appHost}:${APP_PORT}/`)
  await page.waitForLoadState('load')
  await still()
  await page.waitForTimeout(3000)      // the page asks the engine for the farm's data after it loads
  try {
    await s.do(tools)
    await still()
    await page.waitForTimeout(500)
    const file = join(out, `${s.name}.jpg`)
    if (s.clip) await page.locator(s.clip).first().screenshot({ path: file, type: 'jpeg', quality: 82 })
    else await page.screenshot({ path: file, type: 'jpeg', quality: 82 })
    n++
    console.log(`  ✓ ${s.name}`)
  } catch (e) {
    console.log(`  ✗ ${s.name}: ${e.message.split('\n')[0]}`)
    process.exitCode = 1
  }
}
await browser.close()
console.log(`${n} screenshots in guide/docs/img`)
process.exit()
