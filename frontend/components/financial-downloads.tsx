"use client";

import { useEffect, useRef, useState } from "react";

const OPTIONS = [
  ["full-pdf", "Rapport de la sélection active (PDF)", "Active selection report (PDF)"],
  ["global-pdf", "Rapport financier global (PDF)", "Global financial report (PDF)"],
  ["ai-pdf", "Analyses IA (PDF)", "Download AI Insights (PDF)"],
  ["xlsx", "Exporter les données financières (Excel)", "Export Financial Data (Excel)"],
  ["csv", "Exporter les données financières (CSV)", "Export Financial Data (CSV)"],
] as const;
type Format = typeof OPTIONS[number][0];

export default function FinancialDownloads({ apiBaseUrl, body, summaryBody, english }: {
  apiBaseUrl: string; body: string; summaryBody?: string; english: boolean;
}) {
  const menu = useRef<HTMLDetailsElement>(null);
  const request = useRef<AbortController | null>(null);
  const [pending, setPending] = useState<Format | null>(null);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => () => request.current?.abort(), []);

  async function download(format: Format) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setPending(format);
    setMessage("");
    setFailed(false);
    const timeout = window.setTimeout(() => controller.abort("timeout"), 150000);
    try {
      const endpoint = `${apiBaseUrl.replace(/\/$/, "")}/api/insights/exports/${format}`;
      const options = {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
        body: format === "ai-pdf" && summaryBody ? summaryBody : body,
      };
      const response = await fetch(endpoint, options).catch(error => {
        if (controller.signal.aborted) throw error;
        return fetch(endpoint, options);
      });
      if (!response.ok) {
        const error = await response.json().catch(() => null);
        throw new Error(error?.detail?.code ?? "download_unavailable");
      }
      const attachment = response.headers.get("Content-Disposition");
      const filename = attachment?.match(/filename="([a-z0-9_.-]+)"/i)?.[1];
      const file = await response.blob();
      if (!file.size || !filename) throw new Error("download_unavailable");
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      if (menu.current) menu.current.open = false;
      const status = response.headers.get("X-DuoMind-Report-Status");
      const partial = status && !["validated", "data_only"].includes(status);
      setMessage(partial
        ? (english ? "Downloaded with the AI availability or validation status in the report." : "Téléchargé avec le statut de disponibilité ou de validation IA dans le rapport.")
        : (english ? "Download ready." : "Téléchargement prêt."));
    } catch (error) {
      if (controller.signal.aborted && controller.signal.reason !== "timeout") return;
      setFailed(true);
      const detail = error instanceof Error ? error.message : "";
      if (controller.signal.reason === "timeout") {
        setMessage(english ? "The report took too long to generate. Try again." : "La génération a dépassé le délai. Réessayez.");
      } else if (detail === "report_data_unavailable") {
        setMessage(english ? "Financial data for these filters is unavailable." : "Les données correspondant à ces filtres sont indisponibles.");
      } else {
        setMessage(english ? "The file could not be downloaded. Try again." : "Le téléchargement a échoué. Réessayez.");
      }
    } finally {
      window.clearTimeout(timeout);
      request.current = null;
      if (!controller.signal.aborted || controller.signal.reason === "timeout") setPending(null);
    }
  }

  return <div className="relative" data-testid="financial-downloads">
    <details ref={menu} className="group">
      <summary className="cursor-pointer rounded-lg border border-cyan-400/30 px-3 py-1.5 text-xs text-cyan-100 hover:bg-cyan-400/10">
        {pending ? (english ? "Preparing download…" : "Préparation du fichier…") : (english ? "Download" : "Télécharger")}
      </summary>
      <div className="mt-2 grid max-w-xs gap-1 rounded-lg border border-cyan-400/25 bg-[#101a2c] p-2 shadow-lg sm:absolute sm:right-0 sm:z-30 sm:w-72">
        {OPTIONS.map(([format, fr, en]) => <button key={format} type="button" disabled={pending !== null}
          onClick={() => void download(format)} className="rounded px-2 py-2 text-left text-xs text-slate-200 hover:bg-cyan-400/10 disabled:opacity-50">
          {english ? en : fr}
        </button>)}
      </div>
    </details>
    <span role="status" className={failed ? "mt-1 block max-w-56 text-xs text-amber-200" : "sr-only"}>
      {pending ? (english ? "Preparing file…" : "Préparation du fichier…") : message}
    </span>
  </div>;
}
