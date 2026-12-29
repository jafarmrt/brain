// Helpers for long lists: search and export.

/** Arabic and Persian keyboards type different ی and ک; names are stored with the Persian ones. */
export const searchable = (text: string) => text.replace(/ي/g, "ی").replace(/ك/g, "ک").toLowerCase();

export type Cell = string | number | null;

/** One CSV cell. A name that starts like a formula must not run when Excel opens the file. */
export function csvCell(value: Cell): string {
  const text = String(value ?? "");
  const safe = typeof value === "string" && /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return `"${safe.replace(/"/g, '""')}"`;
}

export function downloadCsv<T>(rows: T[], header: string[], cells: (row: T) => Cell[], name: string) {
  const text = [header, ...rows.map(cells)].map((line) => line.map(csvCell).join(",")).join("\r\n");
  // BOM so Excel opens Persian text correctly.
  const blob = new Blob(["\uFEFF" + text], { type: "text/csv;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}
