import { useState } from "react";
import ShimmerButton from "./ShimmerButton";

export const ACCESS_CODE_KEY = "vtt.accessCode";

export default function AccessCodeGate({ onSave }) {
  const [code, setCode] = useState("");

  const submit = (e) => {
    e.preventDefault();
    const trimmed = code.trim();
    if (!trimmed) return;
    localStorage.setItem(ACCESS_CODE_KEY, trimmed);
    onSave(trimmed);
  };

  return (
    <form onSubmit={submit} className="mt-10 flex w-full max-w-xl flex-col gap-3">
      <label htmlFor="access-code" className="text-sm text-[#8a8a99]">
        Escribe el código de acceso que te pasaron (solo la primera vez).
      </label>
      <div className="flex flex-col gap-3 sm:flex-row">
        <input
          id="access-code"
          type="password"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          autoComplete="off"
          className="flex-1 rounded-lg border border-[#232330] bg-[#13131a] px-4 py-3 text-sm text-[#e4e4ea] outline-none focus:border-[#f5a623]"
        />
        <ShimmerButton type="submit" disabled={!code.trim()}>
          guardar
        </ShimmerButton>
      </div>
    </form>
  );
}
