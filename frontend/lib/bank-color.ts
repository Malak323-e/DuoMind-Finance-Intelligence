const colors: Record<string, string> = {
  JPM: "#22d3ee", BAC: "#a78bfa", WFC: "#fb923c", C: "#34d399", GS: "#818cf8", MS: "#f472b6",
};
export function bankColor(bank: string) { return colors[bank] ?? "#94a3b8"; }
