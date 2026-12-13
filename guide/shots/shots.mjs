// The guide's screenshots: one entry per picture, named as the file in guide/docs/img. `do` gets the page there;
// `clip` (a CSS selector) pictures one part of the screen instead of all of it.
const WORKER = { id: 'phone-guide-worker-01', name: 'Ravi’s phone' }
let seeded = false

/** A worker's phone, approvals on, and three entries waiting (for the approvals pages). */
async function waiting(ask) {
  if (seeded) return
  seeded = true
  await ask(`/sync/devices/${WORKER.id}/role`, { role: 'worker' })
  await ask('/sync/role', undefined, WORKER)              // the phone has been seen, so it is listed
  await ask('/approvals/settings', { on: true })
  const day = new Date().toISOString().slice(0, 10)
  await ask('/expenses', { uid: 'guide-bill-0001', day, amount: 350, category: 'labour', what: 'Weeding the pepper block' }, WORKER)
  await ask('/book/work_days', { uid: 'guide-work-0001', day, person: 'Lakshmi', days: 2, task: 'Weeding' }, WORKER)
  await ask('/book/harvest_lots', { uid: 'guide-harv-0001', day, crop: 'Black pepper', weight_kg: 18 }, WORKER)
}

export const SHOTS = [
  // ---------------------------------------------------------------- getting around
  { name: 'home', do: async ({ page }) => { await page.getByText('Adding up the farm').waitFor({ state: 'detached', timeout: 60000 }).catch(() => {}) } },
  { name: 'sidebar', clip: 'aside, nav', do: async () => {} },
  { name: 'map', do: async ({ open }) => open('Farm map') },
  { name: 'journal', do: async ({ open }) => open('Journal') },
  { name: 'planner', do: async ({ open }) => open('Planner') },
  { name: 'harvests', do: async ({ open }) => open('Harvests') },
  { name: 'work', do: async ({ open }) => open('Work and labour') },
  { name: 'money', do: async ({ open }) => open('Money and bills') },
  { name: 'water', do: async ({ open }) => open('Water') },
  { name: 'weather', do: async ({ open }) => open('Weather') },
  { name: 'nature', do: async ({ open }) => open('Nature') },
  { name: 'reports', do: async ({ open }) => open('Reports') },
  { name: 'assistant', do: async ({ open }) => open('Farm assistant') },
  // ---------------------------------------------------------------- adding things, step by step
  { name: 'harvest-add', do: async ({ open, click }) => { await open('Harvests'); await click('Add a harvest') } },
  { name: 'bill-add', do: async ({ open, click, page }) => { await open('Money and bills'); await click('Add a bill'); await page.locator('form.money-form').scrollIntoViewIfNeeded(); await page.waitForTimeout(500) } },
  { name: 'journal-write', do: async ({ open, click }) => { await open('Journal'); await click(/Write today/) } },
  { name: 'work-add', do: async ({ open, page }) => { await open('Work and labour'); await page.getByRole('button', { name: /add|record/i }).first().click(); await page.waitForTimeout(800) } },
  // ---------------------------------------------------------------- the dashboard you arrange
  { name: 'arrange-1', do: async ({ click }) => click(/Arrange/) },
  // ---------------------------------------------------------------- who may see what, and approvals
  { name: 'roles-1', clip: '.wf-roles', do: async ({ page, ask }) => {
    await waiting(ask)
    await page.reload(); await page.waitForTimeout(2500)
    await page.locator('[aria-label="Where the farm is, and which devices have synced"], [title="Where the farm is, and which devices have synced"]').first().click({ force: true })
    await page.waitForTimeout(1200)
  } },
  { name: 'approvals-1', clip: '.ok-wait', do: async ({ page, ask }) => { await waiting(ask); await page.reload(); await page.waitForTimeout(1500) } },
  { name: 'approvals-2', clip: '.ok-wait', do: async ({ page, ask }) => {
    await waiting(ask)
    await page.reload()
    await page.waitForTimeout(1500)
    await page.getByRole('button', { name: 'Send back…' }).nth(1).click()
    await page.getByLabel('Why it is sent back').fill('It was one day, not two')
  } },
]
