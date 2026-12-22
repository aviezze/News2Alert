import type { Message } from "./types";

const FIRST_WAIT = 1_000;
const LONGEST_WAIT = 15_000;
const SILENCE = 30_000; // the server reports every 5 seconds, or later when it is busy
const FIRST_ASK = 4_000;
const ASK = 30_000;
const STILL_HERE = 5 * 60_000; // a free host stops a site that hears nothing for 15 minutes, even with this page open

interface Handlers {
  onMessage: (message: Message) => void;
  onLink: (up: boolean) => void;
  /** The same news as an ordinary request, for networks that let pages through but no live connections. */
  ask?: () => Promise<Message | null>;
}

/** Keeps one live connection open until the returned function is called. */
export function openFeed(url: string, { onMessage, onLink, ask }: Handlers): () => void {
  let socket: WebSocket | null = null;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let silence: ReturnType<typeof setTimeout> | undefined;
  let asking: ReturnType<typeof setTimeout> | undefined;
  let wait = FIRST_WAIT;
  let live = false; // over the live connection
  let answered = false; // by the last ordinary request
  let up = false;

  function link() {
    if ((live || answered) !== up) onLink((up = !up));
  }

  async function askInstead() {
    if (live || !ask) { asking = undefined; return; }
    const message = await ask();
    if (asking === undefined) return; // closed meanwhile
    if (!live) {
      answered = message !== null;
      if (message) onMessage(message);
      link();
    }
    asking = setTimeout(askInstead, ASK);
  }

  function connect() {
    clearTimeout(retry);
    retry = undefined;
    const mine = new WebSocket(url);
    socket = mine;
    listenForSilence();
    mine.onmessage = (event) => {
      if (socket !== mine) return;
      wait = FIRST_WAIT;
      listenForSilence();
      live = true;
      answered = false;
      link();
      onMessage(JSON.parse(event.data));
    };
    mine.onclose = () => {
      if (socket === mine) lost();
    };
  }

  function listenForSilence() {
    clearTimeout(silence);
    silence = setTimeout(lost, SILENCE);
  }

  function lost() {
    clearTimeout(silence);
    socket?.close();
    socket = null;
    live = false;
    link();
    asking ??= setTimeout(askInstead, FIRST_ASK);
    retry = setTimeout(connect, wait);
    wait = Math.min(wait * 2, LONGEST_WAIT);
  }

  function retryNow() {
    if (retry !== undefined) connect();
  }
  const here = setInterval(() => { if (live) socket?.send("still here"); }, STILL_HERE);
  const onVisible = () => document.visibilityState === "visible" && retryNow();

  window.addEventListener("online", retryNow);
  document.addEventListener("visibilitychange", onVisible);
  connect();
  asking = setTimeout(askInstead, FIRST_ASK);

  return () => {
    window.removeEventListener("online", retryNow);
    document.removeEventListener("visibilitychange", onVisible);
    clearTimeout(retry);
    clearTimeout(silence);
    clearInterval(here);
    clearTimeout(asking);
    asking = undefined;
    retry = undefined;
    const open = socket;
    socket = null;
    open?.close();
  };
}
