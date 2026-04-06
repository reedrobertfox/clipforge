import { create } from "zustand";

type ProgressPayload = {
  progress?: number;
  stage?: string;
  message?: string;
};

type ConnectArgs = {
  videoId: number;
  token: string;
  apiBaseUrl: string;
};

type VideoStore = {
  videoId: number | null;
  progress: number;
  stage: string;
  message: string;
  connected: boolean;
  connect: (args: ConnectArgs) => void;
  disconnect: () => void;
  reset: () => void;
  applyProgressPayload: (payload: ProgressPayload) => void;
};

let activeSocket: WebSocket | null = null;

function createWebSocketUrl(apiBaseUrl: string, videoId: number, token: string): string {
  const base = apiBaseUrl.trim() || window.location.origin;
  const normalizedBase = base.endsWith("/") ? base.slice(0, -1) : base;
  const wsBase = normalizedBase.replace(/^http/i, "ws");
  const encodedToken = encodeURIComponent(token);
  return `${wsBase}/api/videos/ws/${videoId}?token=${encodedToken}`;
}

export const useVideoStore = create<VideoStore>((set, get) => ({
  videoId: null,
  progress: 0,
  stage: "idle",
  message: "Waiting to start.",
  connected: false,
  connect: ({ videoId, token, apiBaseUrl }) => {
    get().disconnect();

    const wsUrl = createWebSocketUrl(apiBaseUrl, videoId, token);
    const socket = new WebSocket(wsUrl);
    activeSocket = socket;

    set({
      videoId,
      connected: false,
      stage: "queued",
      message: "Connected to job channel.",
    });

    socket.onopen = () => {
      set({ connected: true, message: "Live progress stream connected." });
    };

    socket.onmessage = (event) => {
      let payload: ProgressPayload;
      try {
        payload = JSON.parse(event.data) as ProgressPayload;
      } catch {
        payload = { message: String(event.data) };
      }
      get().applyProgressPayload(payload);
    };

    socket.onerror = () => {
      set({
        connected: false,
        stage: "error",
        message: "WebSocket error. Check API URL or token.",
      });
    };

    socket.onclose = () => {
      set({ connected: false });
      if (activeSocket === socket) {
        activeSocket = null;
      }
    };
  },
  disconnect: () => {
    if (activeSocket) {
      activeSocket.close();
      activeSocket = null;
    }
    set({ connected: false });
  },
  reset: () => {
    get().disconnect();
    set({
      videoId: null,
      progress: 0,
      stage: "idle",
      message: "Waiting to start.",
      connected: false,
    });
  },
  applyProgressPayload: (payload) => {
    set((state) => ({
      progress:
        typeof payload.progress === "number"
          ? Math.min(100, Math.max(0, Math.round(payload.progress)))
          : state.progress,
      stage: payload.stage ?? state.stage,
      message: payload.message ?? state.message,
    }));
  },
}));
