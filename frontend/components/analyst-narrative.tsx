import { financialText } from "../lib/data-integrity";

function inline(line: string) {
  return line.split(/(\*\*[^*]+\*\*)/).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : part);
}

export default function AnalystNarrative({ text }: { text: string }) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const line of financialText(text).split("\n").map(line => line.trim()).filter(Boolean)) {
    const list = line.startsWith("- ");
    const previous = blocks.at(-1);
    if (list && previous?.list) previous.lines.push(line.slice(2));
    else blocks.push({ list, lines: [list ? line.slice(2) : line] });
  }
  return <div lang="fr" data-testid="analyst-narrative" className="space-y-1 text-sm leading-relaxed">
    {blocks.map(({ list, lines }, i) => {
      if (list) return <ul className="list-disc space-y-1 pl-5" key={i}>{lines.map((line, j) => <li key={j}>{inline(line)}</li>)}</ul>;
      const line = lines[0].replace(/^#{1,6}\s+/, "");
      return <p key={i}>{/^_[^_]+_$/.test(line) ? <em>{line.slice(1, -1)}</em> : inline(line)}</p>;
    })}
  </div>;
}
