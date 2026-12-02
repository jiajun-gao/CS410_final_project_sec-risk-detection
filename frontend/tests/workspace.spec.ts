import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

async function ready(page: Page) {
  await page.goto('/?company=AAPL&comparison=classic');
  await expect(page.locator('.document-pair')).toBeVisible({ timeout: 60000 });
}

test('real comparison, filter, redline, evidence, and exact backend export', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const response = page.waitForResponse(
    (response) => response.url().endsWith('/api/comparisons') && response.status() === 200,
  );
  await ready(page);
  const data = await (await response).json();
  await expect(page.locator('.metric-card.added > strong')).toHaveText(
    String(data.result.counts['Potential addition']),
  );
  await expect(page.locator('.change-item.active')).toBeInViewport();
  await expect(page.locator('.document-text mark').first()).toBeVisible();
  await page.getByRole('button', { name: 'Highlight changes' }).click();
  await expect(page.locator('.document-text mark')).toHaveCount(0);
  await page.getByRole('button', { name: 'Highlight changes' }).click();
  await page
    .getByRole('button', { name: 'Additions', exact: false })
    .filter({ has: page.locator('.filter-dot') })
    .click();
  await expect(page.locator('.badge')).toHaveText('Potential addition');
  await expect(page.locator('.no-counterpart')).toBeVisible();
  await page
    .getByRole('textbox', { name: 'Search passages' })
    .fill('a_nonexistent_disclosure_phrase_839');
  await expect(page.getByText('No passages match these filters.')).toBeVisible();
  await page.getByRole('button', { name: 'Reset filters', exact: true }).click();
  await expect(page.locator('.document-pair')).toBeVisible();
  await page.getByRole('button', { name: 'Export comparison' }).click();
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: /CSV Spreadsheet/ }).click();
  const file = await downloaded;
  const stream = await file.createReadStream();
  const chunks = [];
  for await (const chunk of stream!) chunks.push(chunk);
  expect(Buffer.concat(chunks).toString('utf8')).toBe(data.exports.csv);
  expect(errors).toEqual([]);
});

test('settings rerun, source diagnostics, and dialog keyboard behavior', async ({ page }) => {
  await ready(page);
  await page.getByRole('button', { name: 'TF-IDF alignment' }).click();
  await page.getByRole('radio', { name: /Literal matching/ }).check();
  await page.getByRole('button', { name: 'Apply settings' }).click();
  await expect(
    page.getByText('Settings changed. Select Compare filings to update the results below.'),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Compare filings', exact: true }).click();
  await expect(page.locator('.review-footer')).toContainText('LITERAL · threshold 1.00', {
    timeout: 60000,
  });
  await page.getByRole('button', { name: 'Inspect source extraction' }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Open original SEC filing' })).toHaveAttribute(
    'href',
    /sec\.gov/,
  );
  await page.getByRole('tab', { name: /Later/ }).click();
  await expect(page.getByRole('tab', { name: /Later/ })).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Inspect source extraction' })).toBeFocused();
});

test('Intel source, same-period validation, and no stale company result', async ({ page }) => {
  await ready(page);
  await page.getByRole('button', { name: /^I Intel INTC/ }).click();
  await expect(page.locator('.issuer-identity h2')).toContainText('Intel');
  await expect(page.locator('.document-pair')).toHaveCount(0);
  await expect(
    page.getByRole('checkbox', { name: /I have checked the source previews/ }),
  ).toBeVisible();
  const later = await page.getByRole('combobox', { name: 'Later filing' }).inputValue();
  await page.getByRole('combobox', { name: 'Earlier filing' }).selectOption(later);
  await expect(page.getByRole('button', { name: 'Compare filings', exact: true })).toBeDisabled();
  const earlier = await page
    .getByRole('combobox', { name: 'Earlier filing' })
    .locator('option')
    .first()
    .getAttribute('value');
  await page.getByRole('combobox', { name: 'Earlier filing' }).selectOption(earlier!);
  await expect(
    page.getByRole('checkbox', { name: /I have checked the source previews/ }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Review source extraction' }).click();
  await expect(page.locator('.extraction-status')).toContainText('162 passages');
  await page.keyboard.press('Escape');
  await page.getByRole('checkbox', { name: /I have checked the source previews/ }).check();
  await page.getByRole('button', { name: 'Compare filings', exact: true }).click();
  await expect(page.locator('.document-pair')).toBeVisible({ timeout: 60000 });
  await expect(page.locator('.document-tab').first()).toContainText('FY2024');
});

for (const width of [1920, 1280, 768, 390]) {
  test(`responsive review at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 });
    await ready(page);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    if (width <= 900) {
      await page.getByRole('button', { name: 'Open navigation' }).click();
      await expect(page.getByRole('textbox', { name: 'Find a company' })).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(page.getByRole('button', { name: 'Open navigation' })).toBeFocused();
    }
    await page.getByRole('button', { name: 'TF-IDF alignment' }).click();
    await expect(page.getByRole('dialog')).toBeInViewport();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    await page.keyboard.press('Escape');
    await page.screenshot({ path: `../outputs/react-disclosure-${width}.png`, fullPage: true });
  });
}

test('comparison failure is visible and recoverable', async ({ page }) => {
  await page.route('**/api/comparisons', (route) =>
    route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'The embedding model is unavailable. Choose TF-IDF.' }),
    }),
  );
  await page.goto('/?company=AAPL');
  await expect(page.getByRole('alert')).toContainText('The embedding model is unavailable');
  await expect(page.getByRole('button', { name: 'Compare filings', exact: true })).toBeEnabled();
  await page.unroute('**/api/comparisons');
  await page.getByRole('button', { name: 'Compare filings', exact: true }).click();
  await expect(page.locator('.disclosure-card').first()).toBeVisible({ timeout: 60000 });
});

test('accessible review canvas and dialogs', async ({ page }) => {
  await ready(page);
  const scan = async () => {
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(
        document
          .getAnimations()
          .filter((animation) => animation.effect?.getTiming().iterations !== Infinity)
          .map((animation) => animation.finished.catch(() => undefined)),
      );
    });
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21aa'])
      .analyze();
    expect(
      results.violations.map((violation) => ({
        id: violation.id,
        nodes: violation.nodes.map((node) => ({
          target: node.target,
          summary: node.failureSummary,
        })),
      })),
    ).toEqual([]);
  };
  await scan();
  await page.getByRole('button', { name: 'TF-IDF alignment' }).click();
  await scan();
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Inspect source extraction' }).click();
  await scan();
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 390, height: 844 });
  await scan();
});
