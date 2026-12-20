import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const ru = navigator.language.startsWith("ru");
document.documentElement.lang = ru ? "ru" : "en";
const labels = {
  checking: ru ? "Проверяю соединение…" : "Checking connection…",
  online: ru ? "Сервер доступен" : "Server online",
  offline: ru ? "Сервер недоступен" : "Server unavailable",
};

function App() {
  const [status, setStatus] = useState<keyof typeof labels>("checking");

  async function checkServer() {
    setStatus("checking");
    try {
      const response = await fetch("/healthz", {
        cache: "no-store",
        credentials: "omit",
        signal: AbortSignal.timeout(5000),
      });
      const data: unknown = await response.json();
      const ok = data && typeof data === "object" && "status" in data && data.status === "ok";
      setStatus(response.ok && ok ? "online" : "offline");
    } catch {
      setStatus("offline");
    }
  }

  useEffect(() => {
    void checkServer();
  }, []);

  return (
    <main>
      <header>
        <svg aria-hidden="true" width="36" height="36" viewBox="0 0 32 32" fill="none">
          <rect width="32" height="32" rx="11" fill="#465a87" />
          <path d="M5 17h6l3-9 4 16 3-7h6" stroke="white" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        Google Health Hub
      </header>
      <h1 role="status" data-state={status}>{labels[status]}</h1>
      <p>{ru
        ? "Локальная проверка /healthz. Данные Google Health не запрашиваются."
        : "Local /healthz check. No Google Health records are requested."}</p>
      <button onClick={checkServer} disabled={status === "checking"}>
        {ru ? "Проверить ещё раз" : "Check again"}
      </button>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
