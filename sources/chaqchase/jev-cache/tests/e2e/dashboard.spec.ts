import { test, expect } from '@playwright/test';

test('operator can inspect, filter, label, invalidate, and read configuration', async ({
  page,
}) => {
  const errors: string[] = [];

  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/');
  await page.getByLabel('Operator key').fill('demo-operator-local-only');
  await page.getByRole('button', { name: 'Open console' }).click();
  await expect(page.getByText('Requests', { exact: true })).toBeVisible();
  await expect(page.getByText('Hit rate', { exact: true })).toBeVisible();
  await page.screenshot({ path: 'test-results/dashboard-desktop.png', fullPage: true });

  await page.getByRole('tab', { name: 'Decisions' }).click();
  await page.getByRole('button', { name: 'Outcome' }).click();
  await page.getByRole('option', { name: 'semantic-hit' }).click();
  const row = page.getByRole('row').nth(1);

  await expect(row).toBeVisible();
  await row.getByRole('button').first().click();
  await expect(page.getByRole('heading', { name: /Decision / })).toBeVisible();
  await page.getByRole('button', { name: 'reusable', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Label saved.');

  await page.getByRole('tab', { name: 'Entries' }).click();
  await page.getByRole('row').nth(1).getByRole('button').first().click();
  await expect(page.getByRole('heading', { name: /Stored answer/ })).toBeVisible();
  await page
    .getByRole('row')
    .nth(1)
    .getByRole('button', { name: 'Invalidate', exact: true })
    .click();
  await expect(page.getByRole('status')).toContainText('Entry invalidated.');

  await page.getByRole('tab', { name: 'Config' }).click();
  await expect(page.getByRole('heading', { name: 'Effective configuration' })).toBeVisible();
  await expect(page.locator('pre')).not.toContainText('demo-operator-local-only');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('tab', { name: 'Overview' }).click();
  await page.screenshot({ path: 'test-results/dashboard-mobile.png', fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  expect(errors).toEqual([]);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByLabel('Operator key')).toBeVisible();
});

test('invalid authentication shows a useful error and supports keyboard submission', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByLabel('Operator key').fill('bad-key');
  await page.getByLabel('Operator key').press('Enter');
  await expect(page.getByText(/rejected/)).toBeVisible();
});

test('empty results and network errors remain usable', async ({ page }) => {
  await page.route('**/admin/api/decisions', (route) => route.fulfill({ json: [] }));
  await page.goto('/');
  await page.getByLabel('Operator key').fill('demo-operator-local-only');
  await page.getByRole('button', { name: 'Open console' }).click();
  await expect(page.getByText('No decisions recorded')).toBeVisible();
  await page.route('**/admin/api/metrics', (route) =>
    route.fulfill({ status: 503, json: { error: 'unavailable' } }),
  );
  await page.getByRole('button', { name: 'Refresh', exact: false }).click();
  await expect(page.getByText(/503/)).toBeVisible();
});
