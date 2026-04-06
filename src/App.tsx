import { AnimatePresence, motion } from "framer-motion";
import { FormEvent, useEffect, useMemo, useState } from "react";

import { useVideoStore } from "./store/useVideoStore";

type View = "dashboard" | "editor" | "admin";

type ClipMetadata = {
  title: string;
  description: string;
  hashtags: string;
};

type GenerateResponse = {
  id: number;
  status: string;
  progress: number;
};

type AdminSettingsResponse = {
  openrouter_api_key: string | null;
  openrouter_model: string;
};

const DEFAULT_MODEL = "openai/gpt-4o-mini";

function Tooltip({ label, hint }: { label: string; hint: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative inline-flex items-center gap-2">
      <span>{label}</span>
      <button
        type="button"
        className="h-4 w-4 rounded-full border border-zinc-500 text-[10px] text-zinc-300"
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        aria-label={`${label} hint`}
      >
        i
      </button>
      <AnimatePresence>
        {open ? (
          <motion.div
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 4 }}
            className="absolute left-0 top-7 z-20 w-64 border border-zinc-700 bg-zinc-900 p-2 text-xs text-zinc-200"
          >
            {hint}
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

function App() {
  const [view, setView] = useState<View>("dashboard");

  const [apiBaseUrl, setApiBaseUrl] = useState("http://localhost:8000");
  const [token, setToken] = useState(localStorage.getItem("clipforge_token") ?? "");

  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [clipsCount, setClipsCount] = useState(3);
  const [duration, setDuration] = useState(35);
  const [subtitleFont, setSubtitleFont] = useState("Arial");
  const [subtitleSize, setSubtitleSize] = useState(42);
  const [subtitleColor, setSubtitleColor] = useState("#FFFFFF");
  const [microZoom, setMicroZoom] = useState(true);
  const [noise, setNoise] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [dashboardError, setDashboardError] = useState<string | null>(null);

  const [clipUrl, setClipUrl] = useState("");
  const [clipMetadata, setClipMetadata] = useState<ClipMetadata>({
    title: "",
    description: "",
    hashtags: "",
  });

  const [adminKey, setAdminKey] = useState("");
  const [adminModel, setAdminModel] = useState(DEFAULT_MODEL);
  const [adminStatus, setAdminStatus] = useState("");

  const { videoId, progress, stage, message, connected, connect, reset, applyProgressPayload } = useVideoStore();

  useEffect(() => {
    localStorage.setItem("clipforge_token", token);
  }, [token]);

  useEffect(() => {
    if (progress === 100) {
      const fallbackClipUrl = `${apiBaseUrl.replace(/\/$/, "")}/uploads/clips/${videoId ?? "latest"}/clip_1.mp4`;
      setClipUrl((prev) => prev || fallbackClipUrl);
      setView("editor");
    }
  }, [apiBaseUrl, progress, videoId]);

  const sourceSummary = useMemo(() => {
    if (uploadFile) return `Local file: ${uploadFile.name}`;
    if (youtubeUrl.trim()) return `URL source: ${youtubeUrl.trim()}`;
    return "No source selected";
  }, [uploadFile, youtubeUrl]);

  async function handleGenerate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setDashboardError(null);

    if (!token.trim()) {
      setDashboardError("Paste a JWT token first.");
      return;
    }

    if (!youtubeUrl.trim() && !uploadFile) {
      setDashboardError("Provide a YouTube URL or upload a local file.");
      return;
    }

    if (youtubeUrl.trim() && uploadFile) {
      setDashboardError("Choose only one source: URL or file.");
      return;
    }

    const formData = new FormData();
    if (youtubeUrl.trim()) {
      formData.append("youtube_url", youtubeUrl.trim());
    }
    if (uploadFile) {
      formData.append("file", uploadFile);
    }

    formData.append(
      "generation_settings",
      JSON.stringify({ clips_count: clipsCount, duration }),
    );
    formData.append(
      "subtitle_config",
      JSON.stringify({ font: subtitleFont, size: subtitleSize, color: subtitleColor }),
    );
    formData.append(
      "uniquization_settings",
      JSON.stringify({ micro_zoom: microZoom, noise }),
    );

    setSubmitting(true);
    reset();

    try {
      const response = await fetch(`${apiBaseUrl.replace(/\/$/, "")}/api/videos/generate`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token.trim()}` },
        body: formData,
      });

      if (!response.ok) {
        const text = await response.text();
        throw new Error(text || "Failed to queue generation.");
      }

      const data = (await response.json()) as GenerateResponse;
      applyProgressPayload({
        progress: data.progress,
        stage: data.status,
        message: "Job queued in worker.",
      });
      connect({ videoId: data.id, token: token.trim(), apiBaseUrl });
    } catch (error) {
      const messageText = error instanceof Error ? error.message : "Unexpected error";
      setDashboardError(messageText);
    } finally {
      setSubmitting(false);
    }
  }

  async function loadAdminSettings() {
    setAdminStatus("");
    try {
      const response = await fetch(`${apiBaseUrl.replace(/\/$/, "")}/api/admin/settings`, {
        headers: { Authorization: `Bearer ${token.trim()}` },
      });
      if (!response.ok) {
        throw new Error("Failed to load settings. Ensure you are admin.");
      }
      const data = (await response.json()) as AdminSettingsResponse;
      setAdminKey(data.openrouter_api_key ?? "");
      setAdminModel(data.openrouter_model || DEFAULT_MODEL);
      setAdminStatus("Settings loaded.");
    } catch (error) {
      const messageText = error instanceof Error ? error.message : "Unexpected error";
      setAdminStatus(messageText);
    }
  }

  async function saveAdminSettings(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAdminStatus("");
    try {
      const response = await fetch(`${apiBaseUrl.replace(/\/$/, "")}/api/admin/settings`, {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${token.trim()}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          openrouter_api_key: adminKey,
          openrouter_model: adminModel,
        }),
      });
      if (!response.ok) {
        throw new Error("Failed to save settings. Ensure you are admin.");
      }
      setAdminStatus("Settings updated.");
    } catch (error) {
      const messageText = error instanceof Error ? error.message : "Unexpected error";
      setAdminStatus(messageText);
    }
  }

  function copyText(value: string) {
    if (!value) return;
    void navigator.clipboard.writeText(value);
  }

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100">
      <motion.header
        initial={{ opacity: 0, y: -12 }}
        animate={{ opacity: 1, y: 0 }}
        className="border-b border-zinc-800 px-6 py-4"
      >
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4">
          <div>
            <p className="text-xs uppercase tracking-[0.2em] text-zinc-500">ClipForge</p>
            <h1 className="text-xl font-semibold">AI Short-Form Video Studio</h1>
          </div>
          <div className="flex items-center gap-2">
            <input
              value={apiBaseUrl}
              onChange={(event) => setApiBaseUrl(event.target.value)}
              className="w-56 border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm"
              placeholder="API Base URL"
            />
            <input
              value={token}
              onChange={(event) => setToken(event.target.value)}
              className="w-80 border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm"
              placeholder="JWT token"
            />
          </div>
        </div>
      </motion.header>

      <div className="mx-auto flex w-full max-w-6xl gap-3 px-6 py-4">
        {(["dashboard", "editor", "admin"] as const).map((item) => (
          <button
            key={item}
            type="button"
            onClick={() => setView(item)}
            className={`border px-3 py-2 text-sm capitalize ${
              view === item
                ? "border-cyan-400 bg-cyan-400/10 text-cyan-200"
                : "border-zinc-700 bg-zinc-900 text-zinc-300"
            }`}
          >
            {item}
          </button>
        ))}
      </div>

      <main className="mx-auto w-full max-w-6xl px-6 pb-10">
        <AnimatePresence mode="wait">
          {view === "dashboard" ? (
            <motion.section
              key="dashboard"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              className="space-y-8"
            >
              <form onSubmit={handleGenerate} className="space-y-6 border border-zinc-800 bg-zinc-900/40 p-6">
                <h2 className="text-lg font-semibold">Video Input and Clip Settings</h2>

                <div className="grid gap-3">
                  <label className="text-sm text-zinc-300">YouTube URL</label>
                  <input
                    value={youtubeUrl}
                    onChange={(event) => setYoutubeUrl(event.target.value)}
                    className="border border-zinc-700 bg-zinc-900 px-3 py-2"
                    placeholder="https://youtube.com/watch?v=..."
                  />
                </div>

                <div className="grid gap-3">
                  <label className="text-sm text-zinc-300">Or upload local file</label>
                  <input
                    type="file"
                    accept="video/*"
                    onChange={(event) => setUploadFile(event.target.files?.[0] ?? null)}
                    className="border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm"
                  />
                  <p className="text-xs text-zinc-500">{sourceSummary}</p>
                </div>

                <div className="grid gap-4 md:grid-cols-2">
                  <label className="grid gap-2 text-sm">
                    Clip count: {clipsCount}
                    <input
                      type="range"
                      min={1}
                      max={12}
                      value={clipsCount}
                      onChange={(event) => setClipsCount(Number(event.target.value))}
                    />
                  </label>
                  <label className="grid gap-2 text-sm">
                    Clip duration (s): {duration}
                    <input
                      type="range"
                      min={10}
                      max={90}
                      value={duration}
                      onChange={(event) => setDuration(Number(event.target.value))}
                    />
                  </label>
                </div>

                <div className="grid gap-4 md:grid-cols-3">
                  <label className="grid gap-2 text-sm">
                    Subtitle Font
                    <input
                      value={subtitleFont}
                      onChange={(event) => setSubtitleFont(event.target.value)}
                      className="border border-zinc-700 bg-zinc-900 px-3 py-2"
                    />
                  </label>
                  <label className="grid gap-2 text-sm">
                    Subtitle Size: {subtitleSize}
                    <input
                      type="range"
                      min={26}
                      max={72}
                      value={subtitleSize}
                      onChange={(event) => setSubtitleSize(Number(event.target.value))}
                    />
                  </label>
                  <label className="grid gap-2 text-sm">
                    Subtitle Color
                    <input
                      type="color"
                      value={subtitleColor}
                      onChange={(event) => setSubtitleColor(event.target.value)}
                      className="h-10 w-full border border-zinc-700 bg-zinc-900 p-1"
                    />
                  </label>
                </div>

                <div className="space-y-2 text-sm">
                  <Tooltip
                    label="Micro Zoom"
                    hint="Applies subtle 1.02x zoom and crop variation to reduce duplicate-pattern detection across reposts."
                  />
                  <label className="ml-2 inline-flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={microZoom}
                      onChange={(event) => setMicroZoom(event.target.checked)}
                    />
                    Enable micro zoom anti-detect
                  </label>
                </div>

                <div className="space-y-2 text-sm">
                  <Tooltip
                    label="Noise Layer"
                    hint="Adds low-intensity pixel noise to break frame-level fingerprint similarity while keeping visual quality."
                  />
                  <label className="ml-2 inline-flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={noise}
                      onChange={(event) => setNoise(event.target.checked)}
                    />
                    Enable noise anti-detect
                  </label>
                </div>

                {dashboardError ? <p className="text-sm text-red-300">{dashboardError}</p> : null}

                <motion.button
                  whileHover={{ scale: 1.02 }}
                  whileTap={{ scale: 0.98 }}
                  disabled={submitting}
                  className="border border-cyan-400 bg-cyan-500/20 px-5 py-2 text-sm font-medium text-cyan-100 disabled:opacity-50"
                >
                  {submitting ? "Queueing..." : "Generate Clips"}
                </motion.button>
              </form>

              <section className="space-y-4 border border-zinc-800 bg-zinc-900/40 p-6">
                <h3 className="text-lg font-semibold">Live Pipeline Progress</h3>
                <div className="flex items-center justify-between text-sm text-zinc-300">
                  <p>Video ID: {videoId ?? "not started"}</p>
                  <p>{connected ? "ws connected" : "ws disconnected"}</p>
                </div>
                <div className="h-3 overflow-hidden bg-zinc-800">
                  <motion.div
                    className="h-full bg-cyan-400"
                    animate={{ width: `${progress}%` }}
                    transition={{ type: "spring", stiffness: 80, damping: 20 }}
                  />
                </div>
                <div className="flex items-center justify-between text-sm">
                  <p className="uppercase tracking-wide text-zinc-400">{stage}</p>
                  <p className="font-semibold text-zinc-100">{progress}%</p>
                </div>
                <p className="text-sm text-zinc-300">{message}</p>
              </section>
            </motion.section>
          ) : null}

          {view === "editor" ? (
            <motion.section
              key="editor"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              className="grid gap-6 lg:grid-cols-2"
            >
              <div className="space-y-3 border border-zinc-800 bg-zinc-900/40 p-6">
                <h2 className="text-lg font-semibold">Rendered Clip</h2>
                <input
                  value={clipUrl}
                  onChange={(event) => setClipUrl(event.target.value)}
                  placeholder="Paste clip file URL"
                  className="w-full border border-zinc-700 bg-zinc-900 px-3 py-2"
                />
                <video src={clipUrl || undefined} controls className="aspect-[9/16] w-full bg-black" />
              </div>

              <div className="space-y-4 border border-zinc-800 bg-zinc-900/40 p-6">
                <h2 className="text-lg font-semibold">AI Metadata</h2>
                <label className="grid gap-2 text-sm">
                  Title
                  <textarea
                    value={clipMetadata.title}
                    onChange={(event) => setClipMetadata((prev) => ({ ...prev, title: event.target.value }))}
                    className="min-h-20 border border-zinc-700 bg-zinc-900 px-3 py-2"
                  />
                  <button
                    type="button"
                    onClick={() => copyText(clipMetadata.title)}
                    className="w-fit border border-zinc-700 px-3 py-1 text-xs"
                  >
                    Copy title
                  </button>
                </label>

                <label className="grid gap-2 text-sm">
                  Description
                  <textarea
                    value={clipMetadata.description}
                    onChange={(event) =>
                      setClipMetadata((prev) => ({ ...prev, description: event.target.value }))
                    }
                    className="min-h-28 border border-zinc-700 bg-zinc-900 px-3 py-2"
                  />
                  <button
                    type="button"
                    onClick={() => copyText(clipMetadata.description)}
                    className="w-fit border border-zinc-700 px-3 py-1 text-xs"
                  >
                    Copy description
                  </button>
                </label>

                <label className="grid gap-2 text-sm">
                  Hashtags
                  <textarea
                    value={clipMetadata.hashtags}
                    onChange={(event) => setClipMetadata((prev) => ({ ...prev, hashtags: event.target.value }))}
                    className="min-h-20 border border-zinc-700 bg-zinc-900 px-3 py-2"
                  />
                  <button
                    type="button"
                    onClick={() => copyText(clipMetadata.hashtags)}
                    className="w-fit border border-zinc-700 px-3 py-1 text-xs"
                  >
                    Copy hashtags
                  </button>
                </label>
              </div>
            </motion.section>
          ) : null}

          {view === "admin" ? (
            <motion.section
              key="admin"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              className="space-y-5 border border-zinc-800 bg-zinc-900/40 p-6"
            >
              <h2 className="text-lg font-semibold">Admin: OpenRouter Settings</h2>
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={loadAdminSettings}
                  className="border border-zinc-700 px-4 py-2 text-sm"
                >
                  Load current settings
                </button>
              </div>

              <form onSubmit={saveAdminSettings} className="space-y-4">
                <label className="grid gap-2 text-sm">
                  OpenRouter API Key
                  <input
                    type="password"
                    value={adminKey}
                    onChange={(event) => setAdminKey(event.target.value)}
                    className="border border-zinc-700 bg-zinc-900 px-3 py-2"
                  />
                </label>

                <label className="grid gap-2 text-sm">
                  OpenRouter Model
                  <input
                    value={adminModel}
                    onChange={(event) => setAdminModel(event.target.value)}
                    className="border border-zinc-700 bg-zinc-900 px-3 py-2"
                    placeholder={DEFAULT_MODEL}
                  />
                </label>

                <button type="submit" className="border border-cyan-400 bg-cyan-500/20 px-4 py-2 text-sm">
                  Save settings
                </button>
              </form>
              {adminStatus ? <p className="text-sm text-zinc-300">{adminStatus}</p> : null}
            </motion.section>
          ) : null}
        </AnimatePresence>
      </main>
    </div>
  );
}

export default App;
