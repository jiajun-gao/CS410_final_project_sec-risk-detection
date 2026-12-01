import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from './api';
import type { Catalog, Comparison, Extraction, Settings } from './types';

export function useWorkspace() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [ticker, setTicker] = useState(
    new URLSearchParams(location.search).get('company') || 'AAPL',
  );
  const [oldId, setOldId] = useState('');
  const [newId, setNewId] = useState('');
  const [sources, setSources] = useState<[Extraction, Extraction] | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [settings, setSettings] = useState<Settings>({
    method: 'tfidf',
    threshold: 0.3,
    minor_max: 0.15,
    escalate_cues: true,
  });
  const [acceptUncertain, setAcceptUncertain] = useState(false);
  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const comparisonRequest = useRef<AbortController | null>(null);
  const autoStarted = useRef(false);
  const company = catalog?.companies.find((item) => item.ticker === ticker);

  const loadCatalog = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    try {
      const data = await request<Catalog>('/catalog', { signal });
      setCatalog(data);
      setError('');
      return data;
    } catch (error) {
      if (!signal?.aborted) setError((error as Error).message);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadCatalog(controller.signal);
    return () => controller.abort();
  }, [loadCatalog]);

  useEffect(() => {
    if (!catalog) return;
    const selected =
      catalog.companies.find((item) => item.ticker === ticker) || catalog.companies[0];
    if (!selected) return;
    if (selected.ticker !== ticker) setTicker(selected.ticker);
    setOldId((current) =>
      selected.filings.some((f) => f.filing_id === current)
        ? current
        : selected.filings[0].filing_id,
    );
    setNewId((current) =>
      selected.filings.some((f) => f.filing_id === current)
        ? current
        : selected.filings.at(-1)!.filing_id,
    );
    const url = new URL(location.href);
    url.searchParams.set('company', selected.ticker);
    history.replaceState(null, '', url);
  }, [catalog, ticker]);

  const compare = useCallback(
    async (pair: [Extraction, Extraction], options: Settings, accepted: boolean) => {
      comparisonRequest.current?.abort();
      const controller = new AbortController();
      comparisonRequest.current = controller;
      setComparing(true);
      setError('');
      try {
        const result = await request<Comparison>('/comparisons', {
          method: 'POST',
          signal: controller.signal,
          body: JSON.stringify({
            ...options,
            old_filing_id: pair[0].filing.filing_id,
            new_filing_id: pair[1].filing.filing_id,
            old_revision: pair[0].revision,
            new_revision: pair[1].revision,
            accept_uncertain: accepted,
          }),
        });
        if (!controller.signal.aborted) setComparison(result);
      } catch (error) {
        if (!controller.signal.aborted) setError((error as Error).message);
      } finally {
        if (!controller.signal.aborted) setComparing(false);
      }
    },
    [],
  );

  useEffect(() => {
    comparisonRequest.current?.abort();
    setComparing(false);
    setComparison(null);
    setSources(null);
    setAcceptUncertain(false);
    if (!oldId || !newId) return;
    const controller = new AbortController();
    setSourceLoading(true);
    setError('');
    Promise.all(
      [oldId, newId].map((id) =>
        request<Extraction>(`/filings/${encodeURIComponent(id)}/extraction`, {
          signal: controller.signal,
        }),
      ),
    )
      .then((pair) => {
        if (controller.signal.aborted) return;
        const loaded = pair as [Extraction, Extraction];
        setSources(loaded);
        if (
          !autoStarted.current &&
          loaded.every((s) => ['ok', 'manual'].includes(s.meta.status)) &&
          oldId !== newId
        ) {
          autoStarted.current = true;
          void compare(
            loaded,
            { method: 'tfidf', threshold: 0.3, minor_max: 0.15, escalate_cues: true },
            false,
          );
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted) setError((error as Error).message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setSourceLoading(false);
      });
    return () => {
      controller.abort();
      comparisonRequest.current?.abort();
    };
  }, [oldId, newId, refresh, compare]);

  const selectCompany = (value: string) => {
    comparisonRequest.current?.abort();
    setComparison(null);
    setSources(null);
    setError('');
    setTicker(value);
  };
  const invalidPair =
    !sources ||
    sources[0].filing.fiscal_period_end >= sources[1].filing.fiscal_period_end ||
    sources.some((s) => ['missing', 'failed'].includes(s.meta.status) || !s.paragraphs.length);
  const uncertain = sources?.some((s) => s.meta.status === 'uncertain') || false;
  const staleSettings =
    comparison &&
    Object.entries(settings).some(
      ([key, value]) => comparison.result.params[key as keyof Settings] !== value,
    );
  const activeComparison =
    comparison?.result.old_filing.filing_id === oldId &&
    comparison?.result.new_filing.filing_id === newId
      ? comparison
      : null;

  return {
    catalog,
    company,
    ticker,
    oldId,
    newId,
    sources,
    settings,
    setSettings,
    setOldId,
    setNewId,
    comparison: activeComparison,
    loading,
    comparing,
    sourceLoading,
    error,
    setError,
    selectCompany,
    acceptUncertain,
    setAcceptUncertain,
    uncertain,
    invalidPair,
    staleSettings,
    loadCatalog,
    reloadSources: () => setRefresh((n) => n + 1),
    run: () => sources && compare(sources, settings, acceptUncertain),
  };
}
