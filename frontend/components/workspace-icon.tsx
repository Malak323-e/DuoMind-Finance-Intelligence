const paths: Record<string, string> = {
  overview: "M3 10 12 3l9 7v10H3z M9 20v-6h6v6",
  "company-explorer": "M4 21V7l8-4 8 4v14 M2 21h20 M8 9v2m4-2v2m4-2v2m-8 3v2m4-2v2m4-2v2",
  "financial-comparison": "M4 20V10h4v10M10 20V4h4v16M16 20v-7h4v7M2 20h20",
  "duomind-assistant": "M4 5h16v12H9l-5 4z M8 10h8M8 13h5",
  "risk-intelligence": "M12 3 4 6v5c0 5 3 8 8 10 5-2 8-5 8-10V6z M12 8v5m0 3h.01",
  "ai-research": "M10 4a6 6 0 1 0 0 12 6 6 0 0 0 0-12zm4.5 10.5L21 21",
  "evaluation-lab": "M5 4h14v16H5z M8 8h2m2 0h4M8 12h2m2 0h4M8 16h2m2 0h4",
  "ai-agent-system": "M12 3v5M5 20v-5m14 5v-5M12 8l-7 7m7-7 7 7 M10 2h4v4h-4z M3 18h4v4H3z M17 18h4v4h-4z",
  guide: "M4 4h6a3 3 0 0 1 2 1 3 3 0 0 1 2-1h6v15h-6a3 3 0 0 0-2 1 3 3 0 0 0-2-1H4z M12 5v15",
  glossary: "M5 3h13v17H5z M8 7h7M8 11h7M8 15h5 M3 21h17",
  settings: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2",
};
export default function WorkspaceIcon({ name }: { name: string }) {
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4 shrink-0"><path d={paths[name] ?? paths.overview} /></svg>;
}
