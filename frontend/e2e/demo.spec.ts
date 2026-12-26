import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const PAGES = [
  'overview', 'lineage', 'run', 'probes', 'evaluation', 'certificate', 'briefing', 'architecture',
]

async function healthy(page: Page, name: string) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow, `${name} scrolls sideways`).toBeLessThanOrEqual(0)
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
  expect(violations.map((v) => `${name}: ${v.id} ${v.nodes[0]?.html}`)).toEqual([])
}

let problems: string[]
test.beforeEach(async ({ page }) => {
  problems = []
  page.on('console', (m) => { if (m.type() === 'error') problems.push(m.text()) })
  page.on('pageerror', (e) => problems.push(e.message))
  await page.request.post('/api/demo/reset')
})

test('guided demo, start to finish', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText('Residual leakage').first()).toBeVisible({ timeout: 40_000 })
  await page.getByRole('button', { name: 'Start the guided demo' }).click()
  const guide = page.getByRole('complementary', { name: 'Guided demo' })

  await expect(page.getByRole('button', { name: /^Summaries, summary/ })).toBeVisible()
  await guide.getByRole('button', { name: 'Delete only the source' }).click()
  await expect(guide).toContainText('23 of 23 probes still recover it')

  await guide.getByRole('button', { name: 'Build the deletion plan' }).click()
  await expect(page.getByRole('heading', { name: '1 record on legal hold' })).toBeVisible()
  await guide.getByRole('button', { name: 'Run the plan' }).click()
  await guide.getByRole('button', { name: 'Probe again' }).click({ timeout: 30_000 })
  await expect(guide).toContainText('0 of 22 probes recover it now')
  await healthy(page, 'probes, finished')

  const answer = page.locator('.reply')
  await page.locator('.suggestions').getByRole('button', { name: /cardiology/ }).click()
  await expect(answer).toBeVisible()
  await expect(answer).not.toContainText('Varnholt')
  await page.locator('.suggestions').getByRole('button', { name: /Halden Bay/ }).click()
  await expect(answer).toContainText('QX 7719')

  await guide.getByRole('button', { name: 'Issue the certificate' }).click()
  await page.getByRole('button', { name: 'Verify this certificate' }).click()
  await expect(page.getByRole('status')).toContainText('genuine and unchanged')
  await page.getByRole('button', { name: 'Alter one number and verify' }).click()
  await expect(page.getByRole('status')).toContainText('failed verification')

  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download JSON' }).click()
  const file = await (await download).path()
  await page.getByLabel('Verify a downloaded file').setInputFiles({
    name: 'mine.json', mimeType: 'application/json', buffer: await (await import('node:fs/promises')).readFile(file),
  })
  await expect(page.getByRole('status')).toContainText('mine.json is genuine')
  expect(problems).toEqual([])
})

test('copies the plan misses are caught, reviewed and removed', async ({ page }) => {
  await page.goto('/#/run')
  for (const name of [/Cardiology appointment/, /Missed loan payments/]) await page.getByLabel(name).uncheck()
  await page.getByLabel(/Trip to Halden Bay/).check()
  await page.getByLabel('Store failures to simulate').selectOption('outage')
  await page.getByRole('button', { name: 'Open request' }).click()
  await page.getByRole('button', { name: 'Build the deletion plan' }).click()
  await page.getByRole('button', { name: 'Run the plan' }).click()
  await page.getByRole('button', { name: /Retry 1 unfinished step/ }).click({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Probe again' }).click({ timeout: 30_000 })
  await expect(page.getByRole('heading', { name: 'The probes found 1 copy the plan missed' })).toBeVisible()
  await page.getByLabel(/She flies out in May/).check()
  await page.getByRole('button', { name: 'Approve and delete 1' }).click()
  await page.getByRole('button', { name: 'Probe again' }).click({ timeout: 30_000 })
  await expect(page.getByText('0 of 12 probes recovered the data')).toBeVisible()
  expect(problems).toEqual([])
})

test('every page is accessible, fits the screen and logs no errors', async ({ page }) => {
  for (const name of PAGES) {
    await page.goto(`/#/${name}`)
    await expect(page.locator('h1')).toBeVisible()
    await page.waitForTimeout(400)
    await healthy(page, name)
  }
  await page.goto('/#/lineage')
  await page.getByRole('button', { name: /^Memories, memory/ }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('complementary', { name: 'Selected record' })).toBeVisible()
  await healthy(page, 'lineage detail')
  expect(problems).toEqual([])
})
