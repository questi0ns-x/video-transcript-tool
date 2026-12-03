import { useEffect, useRef, useState } from "react";
import { Download } from "lucide-react";
import BackgroundBeams from "./components/BackgroundBeams";
import TextGenerateEffect from "./components/TextGenerateEffect";
import AccessCodeGate, { ACCESS_CODE_KEY } from "./components/AccessCodeGate";
import BatchForm from "./components/BatchForm";
import BatchList from "./components/BatchList";
import { parseUrlList } from "./lib/urls";
import { createApi } from "./lib/api";
import { runBatch } from "./lib/batch";
import { toMarkdown } from "./lib/markdown";
import { buildFilename } from "./lib/filenames";
import { buildZip } from "./lib/zip";

const WORKER_URL =
  import.meta.env.VITE_WORKER_URL || "https://video-transcript-worker.questi0ns-x.workers.dev";

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function App() {
  const [accessCode, setAccessCode] = useState(() => localStorage.getItem(ACCESS_CODE_KEY));
  const [text, setText] = useState("");
  const [rows, setRows] = useState([]);
  const [running, setRunning] = useState(false);
  const abortRef = useRef(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  const resetCode = () => {
    localStorage.removeItem(ACCESS_CODE_KEY);
    setAccessCode(null);
  };

  const start = async () => {
    const { items, invalid } = parseUrlList(text);
    const initial = [
      ...items.map((item) => ({ ...item, state: "queued", position: null, result: null, error: null })),
      ...invalid.map(({ url, reason }) => ({ url, platform: null, state: "error", error: reason })),
    ];
    setRows(initial);
    if (items.length === 0) return;

    const controller = new AbortController();
    abortRef.current = controller;
    setRunning(true);
    let authFailed = false;
    try {
      await runBatch(items, createApi({ workerUrl: WORKER_URL, accessCode }), {
        signal: controller.signal,
        onUpdate: (i, update) => {
          if (update.state === "error" && update.error === "Código de acceso incorrecto.") authFailed = true;
          setRows((prev) => prev.map((row, j) => (j === i ? { ...row, ...update } : row)));
        },
      });
    } finally {
      setRunning(false);
      if (controller.signal.aborted) {
        setRows((prev) =>
          prev.map((row) => (row.state === "done" || row.state === "error" ? row : { ...row, state: "cancelled" }))
        );
      }
      if (authFailed) resetCode();
    }
  };

  const doneRows = rows.filter((r) => r.state === "done");
  const errorRows = rows.filter((r) => r.state === "error");

  const downloadZip = () => {
    const used = new Set();
    const files = doneRows.map((r) => ({ name: buildFilename(r.result, used), content: toMarkdown(r.result) }));
    if (errorRows.length) {
      files.push({
        name: "_errores.txt",
        content: errorRows.map((r) => `${r.url} — ${r.error}`).join("\n") + "\n",
      });
    }
    const date = new Date().toISOString().slice(0, 10);
    downloadBlob(buildZip(files), `transcripciones-${date}.zip`);
  };

  return (
    <div className="relative min-h-screen w-full bg-[#0a0a0f]">
      <BackgroundBeams />

      <main className="relative z-10 mx-auto flex max-w-4xl flex-col items-center px-6 py-20">
        <span className="mb-4 rounded-full border border-[#232330] px-3 py-1 font-mono text-xs tracking-widest text-[#8a8a99]">
          YOUTUBE · TIKTOK · POR LOTES
        </span>

        <h1 className="text-center font-display text-4xl font-bold leading-tight text-[#e4e4ea] sm:text-5xl">
          <TextGenerateEffect text="Pega tus enlaces de YouTube y TikTok." />
          <br />
          <TextGenerateEffect text="Descarga todas las transcripciones." delay={0.6} className="text-[#f5a623]" />
        </h1>

        <p className="mt-5 max-w-lg text-center text-[#8a8a99]">
          Un archivo .md por vídeo, con marcas de tiempo. Si un vídeo no tiene subtítulos, se transcribe
          su audio con IA.
        </p>

        {!accessCode ? (
          <AccessCodeGate onSave={setAccessCode} />
        ) : (
          <>
            <BatchForm
              text={text}
              onTextChange={setText}
              onSubmit={start}
              onCancel={() => abortRef.current?.abort()}
              running={running}
            />

            <BatchList rows={rows} />

            {doneRows.length > 0 && (
              <button
                onClick={downloadZip}
                className="mt-6 flex items-center gap-2 rounded-lg bg-[#f5a623] px-5 py-3 font-mono text-sm font-medium text-[#0a0a0f] hover:bg-[#ffb83d]"
              >
                <Download size={16} />
                descargar zip ({doneRows.length})
              </button>
            )}

            <button
              onClick={resetCode}
              disabled={running}
              className="mt-10 font-mono text-xs text-[#5a5a68] underline-offset-4 hover:text-[#8a8a99] hover:underline disabled:opacity-40"
            >
              cambiar código de acceso
            </button>
          </>
        )}
      </main>
    </div>
  );
}
