import { createContext, useContext, type ReactNode } from "react";

import type { FilterOptions, Me, MetricDef, PageKey } from "./api";
import { useApi } from "./hooks";

interface AppData {
  me: Me | null;
  metrics: Record<string, MetricDef>;
  options: FilterOptions | null;
  error: string | null;
  /** Whether this person may open a page; links and summaries of other pages stay hidden. */
  can: (page: PageKey) => boolean;
}

const AppContext = createContext<AppData>({ me: null, metrics: {}, options: null, error: null, can: () => false });

export function AppProvider({ children }: { children: ReactNode }) {
  const me = useApi<Me>("me/");
  const catalogue = useApi<MetricDef[]>("metrics/");
  const options = useApi<FilterOptions>("filters/");
  const metrics = Object.fromEntries((catalogue.data ?? []).map((m) => [m.name, m]));
  const can = (page: PageKey) => !!me.data?.pages.includes(page);
  return (
    <AppContext.Provider value={{ me: me.data, metrics, options: options.data, error: me.error ?? options.error ?? catalogue.error, can }}>
      {children}
    </AppContext.Provider>
  );
}

export const useApp = () => useContext(AppContext);
