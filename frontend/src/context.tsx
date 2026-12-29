import { createContext, useContext, type ReactNode } from "react";

import type { FilterOptions, Me, MetricDef } from "./api";
import { useApi } from "./hooks";

interface AppData {
  me: Me | null;
  metrics: Record<string, MetricDef>;
  options: FilterOptions | null;
  error: string | null;
}

const AppContext = createContext<AppData>({ me: null, metrics: {}, options: null, error: null });

export function AppProvider({ children }: { children: ReactNode }) {
  const me = useApi<Me>("me/");
  const catalogue = useApi<MetricDef[]>("metrics/");
  const options = useApi<FilterOptions>("filters/");
  const metrics = Object.fromEntries((catalogue.data ?? []).map((m) => [m.name, m]));
  return (
    <AppContext.Provider value={{ me: me.data, metrics, options: options.data, error: options.error ?? catalogue.error }}>
      {children}
    </AppContext.Provider>
  );
}

export const useApp = () => useContext(AppContext);
