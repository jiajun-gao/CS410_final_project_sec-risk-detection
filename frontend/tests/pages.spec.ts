import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const answer = {
  response:
    'The filing discusses **supply chain exposure**. Review the [original filing](https://www.sec.gov/Archives/test.htm).',
  warnings: ['Review the cited passage in its full context.'],
  evidence: [
    {
      label: 'Potential substantive revision',
      old: null,
      new: {
        paragraph_id: 'AAPL_FY2025_p0042',
        text: 'Supply chain disruptions may affect operations.',
        filing_date: '2025-10-31',
        source_url: 'https://www.sec.gov/Archives/test.htm',
      },
    },
  ],
  quotes: [
    {
      ticker: 'AAPL',
      price: 250,
      currency: 'USD',
      as_of_utc: '2026-11-30T21:00:00Z',
      as_of_basis: 'daily_close',
      source: 'yfinance',
      cache: 'database',
    },
  ],
  trace: [
    { tool: 'search_changes', arguments: { ticker: 'AAPL', query: 'supply chain' }, count: 1 },
  ],
};

async function assistantReady(page: Page) {
  await page.route('**/api/agent/status', (route) =>
    route.fulfill({ json: { available: true, configured: true, database: 'sqlite' } }),
  );
}
async function mockMarket(page: Page) {
  const calls: { tickers: string[]; period: string; refresh: boolean }[] = [];
  await page.route('**/api/market/quotes', (route) => {
    const input = route.request().postDataJSON();
    calls.push(input);
    const intraday = ['1d', '1w'].includes(input.period);
    const dates = intraday
      ? [
          '2026-11-30T14:30:00Z',
          '2026-11-30T15:00:00Z',
          '2026-11-30T15:30:00Z',
          '2026-11-30T16:00:00Z',
        ]
      : ['2026-11-27', '2026-11-28', '2026-11-29', '2026-11-30'];
    return route.fulfill({
      json: {
        quotes: input.tickers.map((ticker: string) => ({
          ticker,
          period: input.period,
          price: 250,
          currency: 'USD',
          change_abs: 5,
          change_pct: 2.04,
          volume: 2000000,
          market_cap: 3000000000000,
          day_low: 240,
          day_high: 251,
          year_low: 180,
          year_high: 270,
          as_of_utc: '2026-11-30T21:00:00Z',
          as_of_basis: 'daily_close',
          cache: 'database',
          source: 'yfinance',
          history_interval: input.period === '1d' ? '5m' : input.period === '1w' ? '30m' : '1d',
          history_cache: 'memory',
          history_as_of_utc: '2026-11-30T16:00:00Z',
          warnings: [],
          history: dates.map((date, i) => ({
            date,
            session_date: date.slice(0, 10),
            close: 240 + i * 2,
            open: 239 + i * 2,
            high: 242 + i * 2,
            low: 238 + i * 2,
            volume: 120000,
          })),
        })),
        errors: [],
        warnings: [],
        filings: Object.fromEntries(
          input.tickers.map((ticker: string) => [
            ticker,
            [
              {
                form: '10-K',
                filing_date: '2026-11-30',
                source_url: 'https://www.sec.gov/Archives/test.htm',
              },
            ],
          ]),
        ),
      },
    });
  });
  return calls;
}
async function scan(page: Page) {
  await page.evaluate(async () => {
    await document.fonts.ready;
    await Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect?.getTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => undefined)),
    );
  });
  const result = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa'])
    .analyze();
  expect(
    result.violations.map((v) => ({
      id: v.id,
      nodes: v.nodes.map((n) => ({ target: n.target, summary: n.failureSummary })),
    })),
  ).toEqual([]);
}

test('research sends bounded history, renders evidence, and retains conversations across pages', async ({
  page,
}) => {
  await assistantReady(page);
  const calls: { query: string; history: { role: string; content: string }[] }[] = [];
  await page.route('**/api/agent/messages', (route) => {
    calls.push(route.request().postDataJSON());
    return route.fulfill({ json: answer });
  });
  await page.goto('/?company=AAPL#research');
  await page.getByRole('button', { name: /Follow the supply chain/ }).click();
  const input = page.getByRole('textbox', { name: 'Research question' });
  await expect(input).toHaveValue(/Search AAPL/);
  await input.fill('Which supply chain passages changed?');
  await input.press('Enter');
  await expect(page.locator('.chat-message.assistant')).toContainText('supply chain exposure');
  expect(calls[0].history).toEqual([]);
  await page.getByText('Cited passages', { exact: true }).click();
  await expect(page.locator('.citation')).toContainText('AAPL_FY2025_p0042');
  await expect(page.locator('.citation a')).toHaveAttribute(
    'href',
    'https://www.sec.gov/Archives/test.htm',
  );
  await expect(page.locator('.agent-quote')).toContainText('UTC');
  await page.getByText('View 1 tool operation').click();
  await expect(page.locator('.tool-trace pre')).toContainText('search_changes');
  await scan(page);
  await input.fill('Explain the context.');
  await input.press('Enter');
  await expect(page.locator('.chat-message.assistant')).toHaveCount(2);
  expect(calls[1].history.map((m) => m.role)).toEqual(['user', 'assistant']);
  await page.locator('a[href="#sources"]').click();
  await expect(page.locator('#data-workspace')).toBeVisible();
  await page.locator('a[href="#research"]').click();
  await expect(page.locator('.chat-message.assistant')).toHaveCount(2);
  await page.getByRole('button', { name: 'New conversation', exact: true }).click();
  await expect(page.locator('.assistant-welcome')).toBeVisible();
  await page
    .getByRole('button', { name: /Which supply chain passages changed\? 4 messages/ })
    .click();
  await expect(page.locator('.chat-message.assistant')).toHaveCount(2);
  await page.reload();
  await page
    .getByRole('button', { name: /Which supply chain passages changed\? 4 messages/ })
    .click();
  await expect(page.locator('.chat-message.assistant')).toHaveCount(2);
});

test('annual report research shows single-filing passages and keeps their sources after reload', async ({
  page,
}) => {
  await assistantReady(page);
  const passage = {
    filing_id: 'COST_2025',
    passage_id: 'COST_2025_p0082',
    section: 'Item 7. Management’s Discussion and Analysis',
    text: 'Membership fee revenue increased with paid membership growth.',
    filing_date: '2025-10-08',
    source_url: 'https://www.sec.gov/Archives/fixture-cost-10k.htm',
  };
  await page.route('**/api/agent/messages', (route) =>
    route.fulfill({
      json: {
        response: 'Management attributes the increase to paid membership growth.',
        passages: [passage],
        evidence: [],
        warnings: [],
        trace: [],
        quotes: [],
      },
    }),
  );
  await page.goto('/#research');
  await page.getByRole('button', { name: /Investigate a company’s business/ }).click();
  const input = page.getByRole('textbox', { name: 'Research question' });
  await expect(input).toHaveValue(/latest 10-K/);
  await input.fill('How does Costco explain membership fee growth in its latest 10-K?');
  await input.press('Enter');
  const card = page.locator('.research-evidence').filter({ hasText: 'Retrieved filing passages' });
  await expect(card.getByText(passage.text)).toBeVisible();
  await expect(card).toContainText(passage.section);
  await expect(card).toContainText(passage.filing_id);
  const link = card.getByRole('link', { name: `Open SEC filing · ${passage.passage_id}` });
  await expect(link).toHaveAttribute('href', passage.source_url);
  await page.reload();
  await expect(link).toBeVisible();
});

test('research failure preserves the draft without duplicating the retried turn', async ({
  page,
}) => {
  await assistantReady(page);
  await page.route('**/api/agent/messages', (route) =>
    route.fulfill({
      status: 503,
      json: { detail: 'The research service is temporarily unavailable.' },
    }),
  );
  await page.goto('/#research');
  const input = page.getByRole('textbox', { name: 'Research question' });
  await input.fill('Check this filing.');
  await page.getByRole('button', { name: 'Send research question' }).click();
  await expect(page.getByRole('alert')).toContainText('temporarily unavailable');
  await expect(input).toHaveValue('Check this filing.');
  await expect(page.locator('.chat-message.user')).toHaveCount(0);
  await page.unroute('**/api/agent/messages');
  await page.route('**/api/agent/messages', (route) => route.fulfill({ json: answer }));
  await input.press('Enter');
  await expect(page.locator('.chat-message.assistant')).toHaveCount(1);
  await expect(page.locator('.chat-message.user')).toHaveCount(1);
});

test('unconfigured research is explicit and does not send requests', async ({ page }) => {
  await page.route('**/api/agent/status', (route) =>
    route.fulfill({ json: { available: false, configured: false, database: 'sqlite' } }),
  );
  await page.goto('/#research');
  await expect(page.getByText('Research assistant unavailable', { exact: true })).toBeVisible();
  await page.getByRole('textbox', { name: 'Research question' }).fill('A question');
  await expect(page.getByRole('button', { name: 'Send research question' })).toBeDisabled();
  await expect(page.getByText(/Configure the research model/)).toBeVisible();
});

test('a delayed reply stays with its original conversation', async ({ page }) => {
  await assistantReady(page);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/api/agent/messages', async (route) => {
    await gate;
    await route.fulfill({ json: answer });
  });
  await page.goto('/#research');
  await page.getByRole('textbox', { name: 'Research question' }).fill('Follow this disclosure.');
  await page.getByRole('button', { name: 'Send research question' }).click();
  await expect(page.getByText('Researching your question', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'New conversation', exact: true }).click();
  release();
  await expect(
    page.getByRole('button', { name: /Follow this disclosure\. 2 messages/ }),
  ).toBeVisible();
  await expect(page.locator('.assistant-welcome')).toBeVisible();
  await page.getByRole('button', { name: /Follow this disclosure\. 2 messages/ }).click();
  await expect(page.locator('.chat-message.assistant')).toHaveCount(1);
  page.once('dialog', async (dialog) => {
    await dialog.accept();
  });
  await page.getByRole('button', { name: 'Delete Follow this disclosure.', exact: true }).click();
  await expect(page.locator('.assistant-welcome')).toBeVisible();
  await expect(
    page.getByRole('button', { name: /Follow this disclosure\. 2 messages/ }),
  ).toHaveCount(0);
});

test('stopping a research request does not append a late answer', async ({ page }) => {
  await assistantReady(page);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/api/agent/messages', async (route) => {
    await gate;
    await route.fulfill({ json: answer }).catch(() => undefined);
  });
  await page.goto('/#research');
  await page.getByRole('textbox', { name: 'Research question' }).fill('Start research.');
  await page.getByRole('button', { name: 'Send research question' }).click();
  await expect(page.getByText('Researching your question', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Stop waiting for response' }).click();
  release();
  await expect(page.getByRole('alert')).toContainText('Server research may still finish');
  await expect(page.locator('.chat-message.assistant')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Send research question' })).toBeVisible();
});

test('market ranges, daily metrics, date-only markers, watchlist, and refresh delegate correctly', async ({
  page,
}) => {
  const calls = await mockMarket(page);
  await page.goto('/?company=AAPL#market');
  await expect(page.locator('.recharts-area-curve')).toBeVisible();
  await page.getByRole('button', { name: '1D', exact: true }).click();
  await expect(page.locator('.price-chart')).toHaveAttribute('aria-label', 'AAPL 1D price history');
  await expect(page.locator('.recharts-area-curve')).toBeVisible();
  expect(calls.at(-1)?.period).toBe('1d');
  await expect(page.locator('.chart-resolution')).toContainText('5-minute bars · UTC');
  await expect(page.locator('.quote-delta')).toContainText('+5.00');
  await expect(page.locator('.filing-event-list')).toContainText('date only');
  await page.getByRole('checkbox', { name: '10-K dates' }).uncheck();
  await expect(page.locator('.recharts-reference-line')).toHaveCount(0);
  await page.getByRole('button', { name: '1W', exact: true }).click();
  await expect(page.locator('.recharts-area-curve')).toBeVisible();
  expect(calls.at(-1)?.period).toBe('1w');
  await expect(page.locator('.chart-resolution')).toContainText('30-minute bars · UTC');
  await page.getByRole('button', { name: 'Refresh prices', exact: true }).click();
  await expect.poll(() => calls.at(-1)?.refresh).toBe(true);
  await page.getByRole('textbox', { name: 'Add a ticker' }).fill('MSFT');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Chart MSFT', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await page.getByRole('button', { name: 'Remove MSFT', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Chart MSFT', exact: true })).toHaveCount(0);
  await page.getByRole('textbox', { name: 'Add a ticker' }).fill('!!!');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Enter a ticker');
  await expect(page.locator('.recharts-area-curve')).toBeVisible();
  await scan(page);
});

test('market auto-refresh pauses outside the market workspace', async ({ page }) => {
  const calls = await mockMarket(page);
  await page.goto('/#market');
  await expect(page.locator('.recharts-area-curve')).toBeVisible();
  await page.clock.install();
  await page.getByRole('combobox', { name: 'Auto-refresh', exact: true }).selectOption('120');
  const before = calls.length;
  await page.clock.fastForward(120001);
  await expect.poll(() => calls.length).toBeGreaterThan(before);
  expect(calls.at(-1)?.refresh).toBe(true);
  await page.locator('a[href="#sources"]').click();
  await expect(page.locator('#data-workspace')).toBeVisible();
  const paused = calls.length;
  await page.clock.fastForward(360001);
  expect(calls.length).toBe(paused);
});

test('market provider failures remain visible without a fabricated chart', async ({ page }) => {
  await page.route('**/api/market/quotes', (route) =>
    route.fulfill({
      json: {
        quotes: [],
        errors: [{ ticker: 'AAPL', message: 'Provider unavailable; no stored snapshot.' }],
        warnings: [],
        filings: {},
      },
    }),
  );
  await page.goto('/?company=AAPL#market');
  await expect(page.getByText('No chart data available', { exact: true })).toBeVisible();
  await expect(
    page.locator('.quote-source').getByText('Quote unavailable', { exact: true }),
  ).toBeVisible();
  await expect(page.getByText(/Provider unavailable/)).toBeVisible();
  await expect(page.locator('.recharts-area-curve')).toHaveCount(0);
});

test('stored filing inspection uses real paragraph text and single-source verification', async ({
  page,
  request,
}) => {
  const inventory = await (await request.get('/api/data/status')).json();
  const filing =
    inventory.filings.find((f: { ticker: string }) => f.ticker === 'INTC') || inventory.filings[0];
  expect(filing).toBeTruthy();
  const source = await (
    await request.get(`/api/filings/${encodeURIComponent(filing.filing_id)}/extraction`)
  ).json();
  await page.goto('/#sources');
  await page.getByRole('combobox', { name: 'Stored company filter' }).selectOption(filing.ticker);
  await page.getByRole('button', { name: `Inspect ${filing.filing_id}`, exact: true }).click();
  await expect(page.locator('.source-inspector')).toBeInViewport();
  await expect(page.locator('.source-passage p')).toHaveText(source.paragraphs[0].text);
  await page
    .getByRole('combobox', { name: 'Extracted paragraph' })
    .selectOption(source.paragraphs[1].id);
  await expect(page.locator('.source-passage p')).toHaveText(source.paragraphs[1].text);
  await page
    .getByRole('textbox', { name: 'Search extracted passages' })
    .fill('nonexistent_qa_phrase_794');
  await expect(page.getByText('No passages match your search.')).toBeVisible();
  await page.getByRole('textbox', { name: 'Search extracted passages' }).fill('');
  await scan(page);
  await page.getByRole('button', { name: 'Verify extraction', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByRole('tab', { name: /Filing/ })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: 'Verify extraction', exact: true })).toBeFocused();
  page.once('dialog', async (dialog) => {
    expect(dialog.message()).toContain('manual database override');
    await dialog.dismiss();
  });
  await page
    .getByRole('button', { name: 'Refresh from EDGAR', exact: true })
    .click({ noWaitAfter: true });
});

test('database reconnect recovers an offline inventory', async ({ page }) => {
  let connected = false;
  await page.route('**/api/data/status', (route) =>
    connected
      ? route.continue()
      : route.fulfill({ json: { database: null, counts: {}, companies: [], filings: [] } }),
  );
  await page.route('**/api/database/reconnect', (route) => {
    connected = true;
    return route.fulfill({ json: { status: 'ok', database: 'sqlite' } });
  });
  await page.goto('/#sources');
  await expect(page.getByText('Database connection unavailable', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: /Reconnect/ }).click();
  await expect(page.getByText('Connected to SQLite', { exact: true })).toBeVisible();
});

for (const width of [1920, 1280, 390]) {
  test(`new workspaces are responsive and accessible at ${width}px`, async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await assistantReady(page);
    await mockMarket(page);
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1100 });
    for (const view of ['research', 'market', 'sources']) {
      await page.goto(`/?company=AAPL#${view}`);
      await expect(page.locator(`.${view === 'sources' ? 'data' : view}-page`)).toBeVisible();
      if (view === 'market') await expect(page.locator('.recharts-area-curve')).toBeVisible();
      if (view === 'sources')
        await expect(page.locator('.filing-table tbody tr').first()).toBeVisible();
      await scan(page);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      ).toBe(true);
      expect(
        await page.locator('.main-shell').evaluate((el) => getComputedStyle(el).backgroundImage),
      ).toContain('gradient');
      await page.screenshot({ path: `../outputs/react-${view}-${width}.png`, fullPage: true });
      if (view === 'sources' && width === 390) {
        await page
          .getByRole('button', { name: /^Inspect / })
          .first()
          .click();
        await expect(page.locator('.source-passage')).toBeVisible();
        await scan(page);
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
        ).toBe(true);
        await page.screenshot({
          path: '../outputs/react-source-inspector-390.png',
          fullPage: true,
        });
      }
    }
    expect(errors).toEqual([]);
  });
}
