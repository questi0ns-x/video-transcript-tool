import ShimmerButton from "./ShimmerButton";

export default function BatchForm({ text, onTextChange, onSubmit, onCancel, running }) {
  const submit = (e) => {
    e.preventDefault();
    if (!running && text.trim()) onSubmit();
  };

  return (
    <form onSubmit={submit} className="mt-10 flex w-full max-w-2xl flex-col gap-3">
      <label htmlFor="url-list" className="sr-only">
        Enlaces de YouTube y TikTok, uno por línea
      </label>
      <textarea
        id="url-list"
        rows={8}
        value={text}
        onChange={(e) => onTextChange(e.target.value)}
        disabled={running}
        placeholder={"Una URL por línea\nhttps://www.youtube.com/watch?v=...\nhttps://www.tiktok.com/@usuario/video/..."}
        className="w-full resize-y rounded-lg border border-[#232330] bg-[#13131a] px-4 py-3 font-mono text-sm text-[#e4e4ea] placeholder:text-[#5a5a68] outline-none focus:border-[#f5a623] disabled:opacity-60"
      />
      <div className="flex justify-end gap-3">
        {running && (
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-[#232330] px-4 py-3 font-mono text-sm text-[#8a8a99] hover:border-[#e08585] hover:text-[#e08585]"
          >
            cancelar
          </button>
        )}
        <ShimmerButton type="submit" disabled={running || !text.trim()}>
          {running ? "transcribiendo..." : "transcribir"}
        </ShimmerButton>
      </div>
    </form>
  );
}
