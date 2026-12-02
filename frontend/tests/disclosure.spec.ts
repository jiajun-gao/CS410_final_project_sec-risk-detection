import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import type { ChangeRow, Comparison, Filing, Label } from '../src/types';

const filings: Filing[] = [2024, 2025].map((year) => ({
  filing_id: `AAPL_FY${year}`,
  ticker: 'AAPL',
  company: 'Apple Inc.',
  cik: '0000320193',
  fiscal_year: `FY${year}`,
  fiscal_period_end: `${year}-09-30`,
  filing_date: `${year}-11-01`,
  source_url: `https://www.sec.gov/Archives/fixture-${year}.htm`,
  accession_number: String(year),
}));
const labels: Label[] = [
  'Potential substantive revision',
  'Potential addition',
  'Potential deletion',
  'Uncertain match / needs review',
  'Minor rewording',
  'Potential substantive revision',
  'Potential addition',
  'Unchanged',
  'Potential substantive revision',
];
const rows: ChangeRow[] = labels.map((label, i) => {
  const paragraph = (side: string) => ({
    id: `${side}-${i}`,
    text:
      i === 4
        ? ''
        : i === 5
          ? 'Long source sentence with supporting evidence. '.repeat(500)
          : `Our ${side === 'old' ? 'previous' : 'current'} supplier arrangements affect operations.`,
    heading: `Supply chain disclosure ${i + 1}`,
    kind: 'paragraph',
    order: i,
    n_words: 10,
  });
  const old = i === 1 || i === 3 ? null : paragraph('old');
  const next = i === 2 || i === 3 ? null : paragraph('new');
  return {
    rank: i + 1,
    label,
    priority: 1 - i / 10,
    reason: 'Changed wording requires source review.',
    similarity: old && next ? 0.7 : null,
    change_ratio: 0.3,
    ambiguous: i === 3,
    number_cue: '',
    negation_cue: '',
    old,
    new: next,
    risk_category: 'operational',
    risk_categories: ['operational'],
    category_evidence: { operational: ['supplier'] },
    summary:
      i === 3
        ? ''
        : 'Supplier arrangements changed. Review the source to understand the disclosure.',
    summary_kind: 'extractive',
    summary_evidence: { side: next ? 'new' : 'old', start: 0, end: 30, truncated: false },
    diff: {
      old: old ? [{ text: old.text, changed: true }] : [],
      new: next ? [{ text: next.text, changed: true }] : [],
    },
  };
});
const comparison: Comparison = {
  result: {
    old_filing: filings[0],
    new_filing: filings[1],
    rows,
    counts: Object.fromEntries(
      labels.map((label) => [label, labels.filter((x) => x === label).length]),
    ) as Record<Label, number>,
    params: { method: 'tfidf', threshold: 0.3, minor_max: 0.15, escalate_cues: true },
  },
  exports: { csv: 'fixture export', json: '{}' },
  source: 'fixture',
  generated_at: '2026-12-01T12:00:00Z',
};
async function ready(page: Page) {
  await page.route('**/api/**', (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/catalog')
      return route.fulfill({
        json: {
          companies: [{ ticker: 'AAPL', name: 'Apple Inc.', cik: '0000320193', filings }],
          database: 'sqlite',
          warnings: [],
          defaults: { thresholds: { tfidf: 0.3, literal: 1, embeddings: 0.6 }, minor_max: 0.15 },
        },
      });
    if (path.endsWith('/extraction'))
      return route.fulfill({
        json: {
          filing: path.includes('2024') ? filings[0] : filings[1],
          paragraphs: [rows[0].old],
          source: 'fixture',
          revision: 'fixture',
          meta: {
            status: 'ok',
            method: 'fixture',
            n_paragraphs: 9,
            section_chars: 5000,
            warnings: [],
            notes: [],
            start_preview: [],
            end_preview: [],
            start_marker: '',
            end_marker: '',
          },
        },
      });
    if (path === '/api/comparisons') return route.fulfill({ json: comparison });
    if (path === '/api/agent/status')
      return route.fulfill({ json: { available: true, configured: true, database: 'sqlite' } });
    return route.fulfill({ status: 404, json: { detail: 'Unexpected test request' } });
  });
  await page.goto('/?company=AAPL');
  await expect(page.locator('.disclosure-card')).toHaveCount(6);
}
const openFirst = async (page: Page) => {
  await page
    .getByRole('button', { name: /^Compare Diff:/ })
    .first()
    .click();
  await expect(page.locator('.disclosure-drawer')).toBeVisible();
};

test('summary pagination, filters and instant classic rollback preserve comparison', async ({
  page,
}) => {
  await ready(page);
  await expect(page.locator('.document-pair')).toHaveCount(0);
  await expect(page.locator('.disclosure-pagination')).toContainText('1–6 of 8');
  await page.getByRole('button', { name: 'Next summary page' }).click();
  await expect(page.locator('.disclosure-card')).toHaveCount(2);
  await page.getByRole('textbox', { name: 'Search passages' }).fill('missing fixture text');
  await expect(page.getByText('No passages match these filters.')).toBeVisible();
  await page.getByRole('button', { name: 'Reset filters', exact: true }).click();
  await expect(page.locator('.disclosure-pagination')).toContainText('1–6 of 9');
  await page.getByRole('button', { name: 'Classic view', exact: true }).click();
  await expect(page.locator('.document-pair')).toBeVisible();
  await expect(page).toHaveURL(/comparison=classic/);
  await page.getByRole('button', { name: 'Summary view', exact: true }).click();
  await expect(page.locator('.document-pair')).toHaveCount(0);
  await expect(page.locator('.disclosure-pagination')).toContainText('1–6 of 9');
});

test('drawer keyboard navigation, absent sources, redlines, focus and scroll restoration', async ({
  page,
}) => {
  await ready(page);
  await openFirst(page);
  await expect(page.locator('body')).toHaveCSS('overflow', 'hidden');
  await expect(page.getByRole('button', { name: 'Previous passage', exact: true })).toBeDisabled();
  await expect(page.locator('.document-text mark')).toHaveCount(2);
  await page.getByRole('button', { name: 'Highlight Diff', exact: true }).click();
  await expect(page.locator('.document-text mark')).toHaveCount(0);
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('.drawer-navigation')).toContainText('2 / 8');
  await expect(page.locator('.no-counterpart')).toHaveCount(1);
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('region', { name: 'Current filing', exact: true })).toContainText(
    'No matched passage',
  );
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('.no-counterpart')).toHaveCount(2);
  await page.keyboard.press('ArrowRight');
  await expect(page.getByText('Empty source passage')).toHaveCount(2);
  await page.keyboard.press('Escape');
  await expect(page.locator('.disclosure-drawer')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /^Compare Diff:/ }).first()).toBeFocused();
  await expect(page.locator('body')).not.toHaveCSS('overflow', 'hidden');
  await openFirst(page);
  await page.mouse.click(10, 300);
  await expect(page.locator('.disclosure-drawer')).toHaveCount(0);
});

test('Ask AI preserves an existing draft, supplies removable context and never auto-sends', async ({
  page,
}) => {
  await ready(page);
  let sent: { query: string } | undefined;
  await page.route('**/api/agent/messages', (route) => {
    sent = route.request().postDataJSON();
    return route.fulfill({
      json: {
        response: 'Fixture research response.',
        evidence: [],
        trace: [],
        warnings: [],
        quotes: [],
      },
    });
  });
  await page.getByRole('link', { name: 'Research assistant', exact: true }).click();
  await page.getByRole('textbox', { name: 'Research question' }).fill('Keep my draft question.');
  await page.getByRole('link', { name: 'Disclosure comparison', exact: true }).click();
  await page.getByRole('button', { name: 'Ask AI', exact: true }).first().click();
  await expect(page.locator('.disclosure-drawer')).toHaveCount(0);
  await expect(page.getByRole('textbox', { name: 'Research question' })).toBeFocused();
  await expect(page.getByRole('textbox', { name: 'Research question' })).toHaveValue(
    'Keep my draft question.',
  );
  await expect(page.locator('.disclosure-context-chip')).toContainText('AAPL');
  expect(sent).toBeUndefined();
  await page.getByRole('button', { name: 'Remove disclosure context' }).click();
  await expect(page.locator('.disclosure-context-chip')).toHaveCount(0);
  await page.getByRole('link', { name: 'Disclosure comparison', exact: true }).click();
  await openFirst(page);
  await page.getByRole('button', { name: 'Ask AI about this change', exact: true }).click();
  await expect(page.locator('.disclosure-drawer')).toHaveCount(0);
  await expect(page.getByRole('textbox', { name: 'Research question' })).toBeFocused();
  await page.getByRole('button', { name: 'Send research question' }).click();
  await expect(page.getByText('Fixture research response.')).toBeVisible();
  expect(sent!.query).toContain('Keep my draft question.');
  expect(sent!.query).toContain('AAPL_FY2024');
  expect(sent!.query).toContain('AAPL_FY2025');
  expect(sent!.query).toContain('old-0');
  expect(sent!.query).toContain(filings[0].source_url);
  expect(sent!.query.length).toBeLessThanOrEqual(8000);
});

test('long text remains scrollable and copy feedback is accessible', async ({ page }) => {
  await ready(page);
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await page
    .getByRole('button', { name: /^Compare Diff:/ })
    .nth(5)
    .click();
  await expect(page.locator('.document-text').first()).toContainText('supporting evidence');
  expect(
    await page
      .locator('.disclosure-drawer-body')
      .evaluate((el) => el.scrollHeight > el.clientHeight),
  ).toBe(true);
  await expect(page.getByRole('button', { name: 'Copy Summary' })).toBeInViewport();
  await page.getByRole('button', { name: 'Copy Summary' }).click();
  await expect(page.locator('.drawer-copy-status')).toHaveText('Copied');
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(
    filings[1].source_url,
  );
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('.drawer-copy-status')).toBeEmpty();
});

test('context-only questions and oversized drafts respect the existing API limit', async ({
  page,
}) => {
  await ready(page);
  let query = '';
  await page.route('**/api/agent/messages', (route) => {
    query = route.request().postDataJSON().query;
    return route.fulfill({
      json: { response: 'Context received.', evidence: [], trace: [], warnings: [], quotes: [] },
    });
  });
  await page.getByRole('button', { name: 'Ask AI', exact: true }).nth(5).click();
  const field = page.getByRole('textbox', { name: 'Research question' });
  await expect(field).toBeFocused();
  await expect(field).toHaveValue('');
  await field.fill('a'.repeat(7990));
  await expect(page.getByRole('button', { name: 'Send research question' })).toBeDisabled();
  await expect(page.getByRole('alert')).toContainText('exceed 8,000 characters');
  await field.fill('');
  await page.getByRole('button', { name: 'Send research question' }).click();
  await expect(page.getByText('Context received.')).toBeVisible();
  expect(query).toContain('Explain the possible business implications');
  expect(query).toContain('[excerpt truncated]');
  expect(query.length).toBeLessThanOrEqual(8000);
});

test('drawer focus stays modal and filtered navigation stops at the final passage', async ({
  page,
}) => {
  await ready(page);
  await page
    .getByRole('button', { name: /Revisions/ })
    .filter({ has: page.locator('.filter-dot') })
    .click();
  await expect(page.locator('.disclosure-card')).toHaveCount(3);
  await openFirst(page);
  await page.keyboard.press('Shift+Tab');
  await expect(page.getByRole('button', { name: 'Ask AI about this change' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: 'Close comparison' })).toBeFocused();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('.drawer-navigation')).toContainText('3 / 3');
  await expect(page.getByRole('button', { name: 'Next passage', exact: true })).toBeDisabled();
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('.drawer-navigation')).toContainText('3 / 3');
  await page.getByRole('button', { name: 'Close comparison' }).click();
  await expect(page.locator('.disclosure-drawer')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Next summary page' })).toBeDisabled();
});

for (const width of [1920, 1280, 768, 390]) {
  test(`summary and drawer fit ${width}px with accessible controls`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 });
    await ready(page);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    for (const state of ['summary', 'drawer']) {
      if (state === 'drawer') await openFirst(page);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      );
      if (state === 'drawer') {
        await expect(
          page.getByRole('button', { name: 'Ask AI about this change' }),
        ).toBeInViewport();
        expect(
          await page
            .locator('.disclosure-drawer-body')
            .evaluate((el) => el.scrollWidth <= el.clientWidth),
        ).toBe(true);
      }
      const audit = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21aa'])
        .analyze();
      expect(
        audit.violations.map((v) => ({ id: v.id, nodes: v.nodes.map((n) => n.target) })),
      ).toEqual([]);
      await page.screenshot({
        path: `../outputs/disclosure-${state}-${width}.png`,
        fullPage: state === 'summary',
      });
    }
  });
}
