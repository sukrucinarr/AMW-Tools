import { useEffect, useState } from "react";

export type Filing = {
  ticker: string;
  companyName: string;
  fiscalYear: number;
  filingDate: string;
  sourceUrl: string;
};

export type FilingsState =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; filings: Filing[] };

type FilingRecord = {
  ticker: string;
  company_name: string;
  fiscal_year: number;
  filing_date: string;
  source_url: string;
};

/** Loads the filing catalogue from GET /filings, once. */
export function useFilings(): FilingsState {
  const [state, setState] = useState<FilingsState>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    fetch("/filings", { signal: controller.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return (await res.json()) as FilingRecord[];
      })
      .then((records) => {
        const filings = records
          .map((record) => ({
            ticker: record.ticker,
            companyName: record.company_name,
            fiscalYear: record.fiscal_year,
            filingDate: record.filing_date,
            sourceUrl: record.source_url,
          }))
          .sort((a, b) => a.ticker.localeCompare(b.ticker));
        setState({ status: "ready", filings });
      })
      .catch(() => {
        if (!controller.signal.aborted) setState({ status: "error" });
      });
    return () => controller.abort();
  }, []);

  return state;
}
