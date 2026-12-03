import { Check, Loader2, X, Clock } from "lucide-react";

const PLATFORM = { youtube: "YouTube", tiktok: "TikTok" };

function stateLabel(row) {
  switch (row.state) {
    case "queued":
      return "en cola";
    case "submitting":
      return row.platform === "youtube" ? "buscando subtítulos" : "enviando al servidor";
    case "waiting":
      return row.position ? `en cola del servidor (#${row.position})` : "en cola del servidor";
    case "running":
      return "transcribiendo con IA";
    case "done":
      return "hecho";
    case "cancelled":
      return "cancelado";
    default:
      return row.error || "error";
  }
}

function StateIcon({ state }) {
  if (state === "done") return <Check size={14} className="text-[#5eead4]" />;
  if (state === "error" || state === "cancelled") return <X size={14} className="text-[#e08585]" />;
  if (state === "queued" || state === "waiting") return <Clock size={14} className="text-[#8a8a99]" />;
  return <Loader2 size={14} className="animate-spin text-[#f5a623]" />;
}

export default function BatchList({ rows }) {
  if (rows.length === 0) return null;
  return (
    <ul className="mt-8 flex w-full max-w-2xl flex-col divide-y divide-[#232330] rounded-lg border border-[#232330] bg-[#13131a]">
      {rows.map((row, i) => (
        <li key={i} className="flex items-start gap-3 px-4 py-3 text-sm">
          <span className="pt-0.5">
            <StateIcon state={row.state} />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[#e4e4ea]" title={row.url}>
              {row.result?.title || row.url}
            </p>
            <p className={`font-mono text-xs ${row.state === "error" ? "text-[#e08585]" : "text-[#8a8a99]"}`}>
              {row.platform ? `${PLATFORM[row.platform]} · ` : ""}
              {stateLabel(row)}
            </p>
          </div>
        </li>
      ))}
    </ul>
  );
}
