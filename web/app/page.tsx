"use client";
import {
  Home,
  TicketPage,
  Equipment,
  Library,
  Login,
  Draft,
  type Profile,
  type Device,
  type Support,
  type Doc,
  type Intent,
} from "./Workspace";
import { House, Laptop, Settings } from "lucide-react";
import { IconButton } from "./IconButton";
import Image from "next/image";
import { useState, useEffectEvent, useEffect, useRef } from "react";
import {
  Plus,
  MessageSquare,
  ChevronDown,
  Database,
  FileText,
  Mic,
  X,
  Check,
  ArrowUp,
  Volume2,
  VolumeX,
  Menu,
  CircleStop,
  ArrowDown,
  AudioLines,
  RotateCcw,
  CalendarDays,
  BookOpen,
  ShieldCheck,
  Ticket,
  LoaderCircle,
} from "lucide-react";
import Markdown from "react-markdown";
import { Preferences, applyTheme, type Choices } from "./Preferences";
import { capture, englishVoice, spoken } from "./voice";

type Answer = {
  route: string;
  request_id?: string;
  question: string;
  title: string;
  headline: string;
  body: string;
  table?: { columns: string[]; rows: string[][] };
  sources: {
    id: string;
    label: string;
    detail: string;
    version?: number;
    effective?: string;
    anchor?: string;
  }[];
  chart?: {
    projected?: boolean;
    left: number;
    carry: number;
    expire: number;
    year: number;
  };
  activity: { label: string; ms: number; provider?: string; model?: string }[];
  duration: number;
  token?: string;
  active_token?: string;
  cancelling?: boolean;
  preview?: { label: string; value: string }[];
};
type Turn = {
  recorded?: string;
  hint?: Intent;
  requestId: string;
  label: string;
  q: string;
  voice: boolean;
  action?: string;
  token?: string;
  answer?: Answer;
  failure?: string;
};
type Chat = { id: string; title: string; items: Turn[] };
const examples = [
  [
    "Check my leave balance",
    "How many paid leave days do I have left?",
    CalendarDays,
  ],
  ["Explain the leave policy", "What is the annual leave policy?", BookOpen],
  [
    "Troubleshoot VPN access",
    "How do I troubleshoot VPN error 809?",
    ShieldCheck,
  ],
  ["Create an IT support ticket", "Draft an IT support ticket.", Ticket],
] as const;
function Brand() {
  return (
    <strong className="brand">
      <Image src="/Orvia-Logo.png" alt="" width={76} height={76} priority />
      Orvia
    </strong>
  );
}
function Chart({ chart: c }: { chart: NonNullable<Answer["chart"]> }) {
  return (
    <section className="chart">
      <div>
        {c.projected ? "Projected annual leave" : "Annual leave"}{" "}
        <span>{c.year}</span>
      </div>
      <div className="bar" aria-hidden>
        {Array.from({ length: c.left }, (_, i) => (
          <i key={i} className={i < c.carry ? "keep" : "lose"} />
        ))}
      </div>
      <footer>
        <span>
          <i className="keep" />
          {c.carry} {c.carry === 1 ? "day" : "days"} to carry forward
        </span>
        <span>
          <i className="lose" />
          {c.expire} {c.expire === 1 ? "day expires" : "days expire"}
        </span>
      </footer>
    </section>
  );
}
function Evidence({ a }: { a: Answer }) {
  const [open, expand] = useState("");
  const src = a.sources.find((s) => s.id === open);
  return (
    <>
      <div className="sources">
        {a.sources.map((s) => (
          <button
            key={s.id}
            aria-expanded={s.id === open}
            onClick={() => expand(open === s.id ? "" : s.id)}
          >
            {s.id === "balance" ? <Database /> : <FileText />}
            {s.label.replace(/\s*§\s*/g, " · ")}
          </button>
        ))}
      </div>
      {src && (
        <div className="excerpt">
          {src.detail}
          {src.version && (
            <small>
              {src.anchor} · v{src.version} · Effective {src.effective}
            </small>
          )}
        </div>
      )}
      {a.activity.length > 0 && (
        <details>
          <summary>
            <ChevronDown /> Activity
          </summary>
          {a.activity.map((v, i) => (
            <div key={i}>
              {v.label}
              {v.provider && " · " + v.provider + " / " + v.model}
              <span>{v.ms} ms</span>
            </div>
          ))}
          <div>
            Total request<span>{a.duration} ms</span>
          </div>
        </details>
      )}
    </>
  );
}

async function post(
  path: string,
  data: object,
  signal?: AbortSignal,
  sessionTag = "",
) {
  const audio = data instanceof Blob;
  const res = await fetch("/api/" + path, {
    method: "POST",
    signal,
    headers: {
      "x-orvia": "1",
      "x-session-tag": sessionTag,
      "content-type": audio ? data.type : "application/json",
    },
    body: audio ? data : JSON.stringify(data),
  });
  if (res.status === 401 && path !== "login")
    window.dispatchEvent(new Event("expired"));
  if (res.status === 429 && process.env.NEXT_PUBLIC_PORTFOLIO === "1")
    throw Error(audio
      ? "Transcription is temporarily unavailable. You can type your question."
      : "Demo busy. Please retry in a minute.");
  if (!res.ok)
    throw Error(
      res.status === 401
        ? "Session expired. Reconnect to continue."
        : res.status === 413
          ? "Recording too large. Try a shorter question."
          : res.status === 422
            ? audio
              ? "No clear speech detected. Please try again."
              : "Please try a clear, shorter question."
            : res.status === 502
              ? "Transcription failed. Try a shorter question."
              : "Service unavailable. Please try again.",
    );
  return res.json();
}
function Duration({ limit }: { limit: number }) {
  const [seconds, set] = useState(0);
  useEffect(() => {
    const start = performance.now();
    const timer = setInterval(
      () => set(Math.floor((performance.now() - start) / 1000)),
      500,
    );
    return () => clearInterval(timer);
  }, []);
  return (
    <time>
      {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
      {seconds >= limit - 15 && (
        <strong> · {Math.max(0, limit - seconds)}s left</strong>
      )}
    </time>
  );
}
function Copy({ text }: { text: string }) {
  return (
    <Markdown skipHtml disallowedElements={["img", "a"]} unwrapDisallowed>
      {text}
    </Markdown>
  );
}
export default function Page() {
  const [chats, setChats] = useState<Chat[]>([]),
    [id, select] = useState(""),
    [online, setOnline] = useState(false),
    [ready, setReady] = useState(false),
    [live, setLive] = useState(false),
    [busy, wait] = useState(""),
    [error, report] = useState(""),
    [text, edit] = useState(""),
    [drawer, toggle] = useState(false),
    [listening, listen] = useState(false),
    [saving, setSaving] = useState(false),
    [speaking, say] = useState(""),
    [retry, fail] = useState(""),
    [origin, setOrigin] = useState<"typed" | "voice">("typed"),
    [away, setAway] = useState(false),
    [menu, popup] = useState(false);
  const scroll = useRef<HTMLDivElement>(null),
    follow = useRef(true),
    canvas = useRef<HTMLCanvasElement>(null),
    stop = useRef<((send: boolean) => void) | null>(null),
    input = useRef<HTMLTextAreaElement>(null),
    generation = useRef(0),
    sessionTag = useRef(""),
    request = useRef<AbortController | null>(null),
    utterance = useRef<SpeechSynthesisUtterance | null>(null),
    identity = useRef<HTMLDivElement>(null);
  const sending = useRef(new Map<string, AbortController>());
  function abortSubmissions() {
    for (const controller of sending.current.values()) controller.abort();
    sending.current.clear();
  }
  const review = origin === "voice";
  const active = chats.find((c) => c.id === id);
  const last = active?.items.at(-1);
  const pending = !!last && !last.answer && !last.failure;
  const disabled = pending || !!busy || listening || !ready;
  function hush() {
    utterance.current = null;
    window.speechSynthesis?.cancel();
    say("");
  }
  function speak(a: Answer, key: string) {
    hush();
    fail("");
    report("");
    if (key === speaking) return;
    if (!window.speechSynthesis) {
      report("Speech playback is unavailable in this browser.");
      return;
    }
    const table = a.table;
    const content = [
      a.headline,
      ...(a.preview?.map(({ label, value }) => label + ". " + value) ?? []),
      ...(!a.preview && a.body ? [a.body] : []),
      ...(table?.rows.map(
        ([metric, ...values]) =>
          metric.replace(" (%)", " as a percentage") +
          ". " +
          values
            .map(
              (value, i) =>
                (table.columns.length > 2 ? table.columns[i + 1] + ", " : "") +
                (value === "—"
                  ? "not applicable"
                  : value.replace(/%/g, " percent")),
            )
            .join(". "),
      ) ?? []),
    ]
      .join(". ")
      .replace(/\.\.(?= |$)/g, ".");
    const u = new SpeechSynthesisUtterance(spoken(content));
    u.voice = englishVoice();
    u.lang = u.voice?.lang || "en-IN";
    u.rate = 0.97;
    utterance.current = u;
    u.onstart = () => {
      if (utterance.current === u) say(key);
    };
    u.onend = () => {
      if (utterance.current === u) {
        say("");
        utterance.current = null;
      }
    };
    u.onerror = () => {
      if (utterance.current === u) {
        say("");
        fail(key);
        report("Playback failed. Try the replay button.");
        utterance.current = null;
      }
    };
    try {
      speechSynthesis.speak(u);
    } catch {
      if (utterance.current === u) {
        hush();
        fail(key);
        report("Playback failed. Try the replay button.");
      }
    }
  }
  function reset() {
    generation.current++;
    request.current?.abort();
    request.current = null;
    stop.current?.(false);
    stop.current = null;
    hush();
    listen(false);
    fail("");
    report("");
    edit("");
    wait("");
    setOrigin("typed");
    toggle(false);
    popup(false);
    follow.current = true;
    setAway(false);
  }
  const channel = useRef<BroadcastChannel | null>(null);
  const [profile, user] = useState<Profile | null>(null);
  const [route, routeTo] = useState("home");
  const [docs, library] = useState<Doc[]>([]);
  const [devices, inventory] = useState<Device[]>([]);
  const [tickets, rows] = useState<Support[] | null>(null);
  const [problem, issue] = useState(false);
  const [count, badge] = useState(0);
  const [mode, loginMode] = useState("");
  const [page, refId = ""] = route.split("/");
  const [editing, revise] = useState<
    | { token: string; category: string; note: string; asset?: string }
    | undefined
  >();
  const home = page === "home",
    chat = page === "chat";
  function navigate(dest: string, push = true) {
    if (
      !/^(home|chat|settings|knowledge|tickets|equipment|create|edit)(\/[\w.-]+)?$/.test(
        dest,
      )
    )
      dest = "home";
    reset();
    if (push && location.hash !== "#" + dest)
      history.pushState(null, "", "#" + dest);
    select(dest.startsWith("chat/") ? dest.slice(5) : "");
    routeTo(dest);
    if (!dest.startsWith("edit")) revise(undefined);
    requestAnimationFrame(() => {
      if (matchMedia("(max-width:900px)").matches)
        document.querySelector<HTMLButtonElement>("header .mobile")?.focus();
      else if (dest === "chat") input.current?.focus();
    });
  }
  function clear() {
    reset();
    abortSubmissions();
    sessionTag.current = "";
    setReady(false);
    select("");
    setChats([]);
    user(null);
    library([]);
    inventory([]);
    rows(null);
    issue(false);
    badge(0);
    setSaving(false);
    revise(undefined);
  }
  function expire() {
    clear();
    history.replaceState(null, "", "#home");
    loginMode("expired");
  }
  async function read(path: string, tag: string) {
    const r = await fetch("/api/" + path, {
      headers: { "x-session-tag": tag },
      cache: "no-store",
    });
    if (r.status === 401 && tag === sessionTag.current) expire();
    if (!r.ok) throw Error("Couldn’t load your workspace.");
    return r.json();
  }
  const ticketVersion = useRef(0);
  async function refresh(tag: string) {
    const version = ++ticketVersion.current;
    try {
      const data = await read("tickets", tag);
      if (tag === sessionTag.current && version === ticketVersion.current) {
        rows(data.items);
        badge(data.active);
        issue(false);
      }
    } catch {
      if (tag === sessionTag.current) {
        issue(true);
        badge(0);
      }
    }
  }
  async function connect(who?: string, password?: string) {
    const initial = who === undefined;
    clear();
    loginMode(password ? "signing" : "loading");
    const epoch = generation.current;
    try {
      let s: Profile = initial
        ? await read("me", "")
        : password
          ? await post("login", { username: who, password })
          : await post("session", { owner: who });
      if (epoch !== generation.current) return;
      if (!s.tag && s.mode === "demo") s = await post("session", {});
      if (!s.tag) {
        applyTheme("system");
        loginMode("authenticated");
        return;
      }
      if (epoch !== generation.current) return;
      sessionTag.current = s.tag;
      if (!initial) {
        channel.current?.postMessage("change");
        history.replaceState(null, "", "#home");
      }
      const [data, assets] = await Promise.all([
        read("workspace", s.tag),
        read("equipment", s.tag),
      ]);
      if (epoch !== generation.current) return;
      const dest = location.hash.slice(1) || "home";
      const path = dest.split("/")[0];
      const valid =
        (!dest.startsWith("chat/") ||
          data.chats.some((c: Chat) => c.id === dest.slice(5))) &&
        [
          "home",
          "chat",
          "settings",
          "knowledge",
          "tickets",
          "equipment",
          "create",
        ].includes(path);
      navigate(valid ? dest : "home", false);
      setChats(data.chats);
      library(data.docs);
      inventory(assets.devices);
      user(s);
      applyTheme(s.appearance);
      setLive(s.live);
      setOnline(true);
      setReady(true);
      loginMode(s.mode);
      void refresh(s.tag);
    } catch {
      if (epoch !== generation.current) return;
      loginMode(password ? "authenticated" : "error");
      report(
        password
          ? "Sign-in unsuccessful. Check your details or wait a minute and try again."
          : "Couldn’t connect to Orvia.",
      );
    }
  }
  async function logout() {
    try {
      await post("logout", {}, undefined, sessionTag.current);
    } catch {
      report("Couldn’t confirm sign-out. Please retry.");
      return;
    }
    expire();
    applyTheme("system");
    loginMode("authenticated");
    channel.current?.postMessage("change");
  }
  const queue = useRef(Promise.resolve());
  const revision = useRef(0);
  function preference(patch: Partial<Choices>) {
    if (!profile) return;
    if (patch.appearance) applyTheme(patch.appearance);
    else hush();
    const tag = sessionTag.current;
    const version = ++revision.current;
    user({ ...profile, ...patch });
    report("");
    setSaving(true);
    queue.current = queue.current.then(async () => {
      if (tag !== sessionTag.current) return;
      try {
        await post("preferences", patch, undefined, tag);
      } catch {
        if (tag !== sessionTag.current) return;
        report("Unable to save preference. Please retry.");
        if (version === revision.current) {
          const data = await read("me", tag).catch(() => null);
          if (
            data?.tag === tag &&
            sessionTag.current === tag &&
            version === revision.current
          ) {
            user(data);
            applyTheme(data.appearance);
          }
        }
      } finally {
        if (tag === sessionTag.current && version === revision.current)
          setSaving(false);
      }
    });
  }
  const mute = profile?.muted ?? false;
  const init = useEffectEvent(() => void connect());
  const invalidate = useEffectEvent(() => {
    generation.current++;
    abortSubmissions();
  });
  const changed = useEffectEvent(() => expire());
  const pop = useEffectEvent(() => {
    if (ready) navigate(location.hash.slice(1) || "home", false);
  });
  const check = useEffectEvent(async () => {
    const tag = sessionTag.current;
    if (!tag || !ready || saving) return;
    const version = revision.current;
    try {
      const data = await read("me", tag);
      if (tag !== sessionTag.current) return;
      if (data.tag !== tag) {
        expire();
        return;
      }
      setOnline(true);
      if (
        version === revision.current &&
        (data.muted !== mute ||
          data.readTyped !== profile?.readTyped ||
          data.appearance !== profile?.appearance)
      ) {
        user(data);
        applyTheme(data.appearance);
      }
      void refresh(tag);
    } catch {
      setOnline(false);
    }
  });
  useEffect(() => {
    if (!profile) return;
    const timer = setTimeout(
      () => changed(),
      Math.max(0, profile.expiry * 1000 - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [profile]);
  useEffect(() => {
    const start = setTimeout(() => init(), 0);
    const timer = setInterval(() => {
      if (process.env.NEXT_PUBLIC_PORTFOLIO !== "1" && !document.hidden)
        void check();
    }, 30000);
    const bc = new BroadcastChannel("orvia-session");
    channel.current = bc;
    bc.onmessage = () => changed();
    const expired = () => changed();
    const back = () => pop();
    const focus = () => void check();
    const pageshow = (event: PageTransitionEvent) => {
      if (event.persisted) changed();
    };
    const outside = (e: PointerEvent) => {
      if (!identity.current?.contains(e.target as Node)) popup(false);
    };
    document.addEventListener("pointerdown", outside);
    window.addEventListener("expired", expired);
    window.addEventListener("popstate", back);
    window.addEventListener("focus", focus);
    window.addEventListener("pageshow", pageshow);
    return () => {
      clearTimeout(start);
      clearInterval(timer);
      bc.close();
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("expired", expired);
      window.removeEventListener("popstate", back);
      window.removeEventListener("focus", focus);
      window.removeEventListener("pageshow", pageshow);
      invalidate();
      utterance.current = null;
      stop.current?.(false);
      request.current?.abort();
      window.speechSynthesis?.cancel();
    };
  }, []);
  const hadDrawer = useRef(false);
  useEffect(() => {
    if (!drawer) {
      if (hadDrawer.current)
        document.querySelector<HTMLButtonElement>("header .mobile")?.focus();
      hadDrawer.current = false;
      return;
    }
    hadDrawer.current = true;
    document.querySelector<HTMLButtonElement>("aside .new")?.focus();
    const dismiss = (e: KeyboardEvent) => {
      if (e.key === "Escape") toggle(false);
    };
    const resize = () => {
      if (window.innerWidth > 900) toggle(false);
    };
    window.addEventListener("keydown", dismiss);
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("keydown", dismiss);
      window.removeEventListener("resize", resize);
    };
  }, [drawer]);
  function bottom() {
    follow.current = true;
    const el = scroll.current;
    if (el) el.scrollTop = el.scrollHeight;
  }
  useEffect(() => {
    if (follow.current) bottom();
  }, [active, busy, error, review]);
  async function submit(
    q: string,
    action?: string,
    token?: string,
    retryTurn?: Turn,
    hint?: Intent,
  ) {
    if (
      (!action && q.length > 1200) ||
      disabled ||
      request.current ||
      (!q.trim() && !action)
    )
      return;

    const thread = id || crypto.randomUUID();
    if (sending.current.has(thread)) return;
    const epoch = generation.current;
    const turn: Turn = {
      requestId: retryTurn?.requestId ?? crypto.randomUUID(),
      q,
      action,
      token,
      hint: retryTurn?.hint ?? hint,
      voice: retryTurn?.voice ?? (origin === "voice" && !action && q === text),
      label:
        retryTurn?.label ??
        (action
          ? q || (action === "confirm" ? "Confirm" : "Cancel")
          : q.trim()),
    };
    const shouldSpeak = turn.voice
      ? !mute
      : !!profile?.readTyped && !action && !hint;
    hush();
    report("");
    if (!retryTurn && !action) {
      setOrigin("typed");
      edit("");
    }
    follow.current = true;
    setAway(false);
    const controller = new AbortController();
    sending.current.set(thread, controller);
    setChats((prev) => {
      const current = prev.find((c) => c.id === thread);
      const items = current?.items ?? [];
      const chat = {
        id: thread,
        title: current?.title ?? "Helpdesk",
        items: retryTurn
          ? items.map((item) =>
              item.requestId === turn.requestId ? turn : item,
            )
          : [...items, turn],
      };
      return [chat, ...prev.filter((c) => c.id !== thread)].slice(0, 40);
    });
    if (id !== thread) {
      history.pushState(null, "", "#chat/" + thread);
      routeTo("chat/" + thread);
      revise(undefined);
    }
    select(thread);
    function settle(update: Partial<Turn>) {
      setChats((prev) =>
        prev.map((c) =>
          c.id !== thread
            ? c
            : {
                ...c,
                title:
                  update.answer && c.title === "Helpdesk"
                    ? update.answer.title
                    : c.title,
                items: c.items.map((item) =>
                  item.requestId === turn.requestId
                    ? { ...item, ...update }
                    : item,
                ),
              },
        ),
      );
    }
    try {
      const a: Answer = await post(
        "ask",
        {
          ...turn.hint,
          thread,
          q: action ? "" : q,
          action,
          token,
          request_id: turn.requestId,
        },
        controller.signal,
        sessionTag.current,
      );
      if (controller.signal.aborted) return;
      if (a.request_id && a.request_id !== turn.requestId)
        throw Error("The response could not be matched. Please retry.");
      settle({
        answer: a,
        q: "",
        label: action ? turn.label : a.question || turn.label,
      });
      if (a.route === "action") void refresh(sessionTag.current);
      if (epoch === generation.current && shouldSpeak) speak(a, turn.requestId);
    } catch (e) {
      if (controller.signal.aborted) return;
      const msg = (e as Error).message;
      settle({
        failure: msg.includes("Session expired") || msg.startsWith("Demo busy")
          ? msg
          : action
            ? "I couldn’t verify the result. Retry to check the same request."
            : "I couldn’t get a reply. Please retry.",
      });
      if (msg.includes("Session expired")) {
        expire();
      }
    } finally {
      if (sending.current.get(thread) === controller)
        sending.current.delete(thread);
      if (epoch === generation.current && follow.current)
        input.current?.focus({ preventScroll: true });
    }
  }
  async function transcribe(blob: Blob, epoch: number) {
    wait("Transcribing…");
    const controller = new AbortController();
    request.current = controller;
    try {
      const r = await post(
        "voice?thread=" + (id || crypto.randomUUID()) + "&review=true",
        blob,
        controller.signal,
        sessionTag.current,
      );
      if (epoch !== generation.current) return;
      const combined = [text.trimEnd(), r.transcript.trim()]
        .filter(Boolean)
        .join(" ");
      edit(combined);
      if (combined.length > 1200)
        report("Over 1,200 characters. Shorten the draft before sending.");
      setOrigin("voice");
      if (combined.length <= 1200 && r.uncertain)
        report("Some words were unclear. Check the transcript before sending.");
      setTimeout(() => input.current?.focus(), 0);
    } catch (e) {
      if (epoch === generation.current) {
        const msg = (e as Error).message;
        report(msg);
        if (msg.includes("Session expired")) expire();
      }
    } finally {
      if (epoch === generation.current) {
        request.current = null;
        wait("");
      }
    }
  }
  async function record() {
    if (!profile || disabled) return;
    hush();
    report("");
    if (!live) {
      report(
        process.env.NEXT_PUBLIC_PORTFOLIO === "1"
          ? "Voice input is off for this demo. You can still type and replay answers."
          : "Voice input needs GROQ_API_KEY in the server .env file. You can still type and replay answers.",
      );
      return;
    }
    const epoch = generation.current;
    wait("Requesting microphone…");
    try {
      const cancel = await capture(
        profile.clipSeconds,
        () => canvas.current,
        (blob, problem) => {
          if (epoch !== generation.current) return;
          stop.current = null;
          listen(false);
          if (problem) report(problem);
          if (blob) void transcribe(blob, epoch);
        },
      );
      if (epoch !== generation.current) {
        cancel(false);
        return;
      }
      stop.current = cancel;
      listen(true);
    } catch {
      if (epoch === generation.current)
        report(
          "Microphone unavailable. Allow microphone access in Chrome or Edge, then retry.",
        );
    } finally {
      if (epoch === generation.current) wait("");
    }
  }
  const conversation = (
    <div className="viewport">
      <div
        className="scroll"
        ref={scroll}
        onScroll={(e) => {
          const el = e.currentTarget;
          follow.current =
            el.scrollHeight - el.clientHeight - el.scrollTop < 64;
          setAway(!follow.current);
        }}
      >
        <div
          className="thread"
          key={id}
          role="log"
          aria-label="Conversation"
          aria-relevant="additions text"
        >
          {!active && (
            <section className="welcome">
              <Brand />
              <h1>How can I help?</h1>
              <p>Ask about your leave, workplace policies or IT support.</p>
              <div>
                {examples.map(([label, q, Icon]) => (
                  <button
                    key={label}
                    disabled={disabled}
                    onClick={() => submit(q)}
                  >
                    <Icon />
                    {label}
                  </button>
                ))}
              </div>
            </section>
          )}
          {active?.items.map((turn, i) => {
            const key = turn.requestId,
              a = turn.answer;
            if (!a)
              return (
                <article key={key}>
                  <div className="bubble">
                    {turn.label.replace(/§/g, "Section ")}
                  </div>
                  <div className="by">
                    <Brand />
                    {!turn.failure && (
                      <span role="status" className="thinking">
                        Thinking
                        <i />
                        <i />
                        <i />
                      </span>
                    )}
                  </div>
                  {turn.failure && (
                    <div className="actions">
                      <span role="alert">{turn.failure}</span>
                      {i === active.items.length - 1 && (
                        <button
                          disabled={disabled}
                          onClick={() =>
                            void submit(turn.q, turn.action, turn.token, turn)
                          }
                        >
                          Retry
                        </button>
                      )}
                    </div>
                  )}
                </article>
              );
            const playing = speaking === key;
            const label = playing
              ? "Stop playback"
              : retry === key
                ? "Retry playback"
                : "Play answer";
            return (
              <article key={key}>
                <div className="bubble">
                  {turn.label.replace(/§/g, "Section ")}
                </div>
                <div className="by">
                  <Brand />
                  <IconButton
                    aria-label={label}
                    disabled={disabled}
                    onClick={() => speak(a, key)}
                  >
                    {playing ? (
                      <CircleStop />
                    ) : retry === key ? (
                      <RotateCcw />
                    ) : (
                      <Volume2 />
                    )}
                  </IconButton>
                  {playing && (
                    <span role="status">
                      <AudioLines />
                      Speaking
                    </span>
                  )}
                </div>
                <div aria-live="polite" className="copy">
                  {a.chart || a.route === "balance" || a.token ? (
                    <h2>{a.headline}</h2>
                  ) : (
                    <Copy text={a.headline} />
                  )}
                  {a.preview ? (
                    <dl className="preview">
                      {a.preview.map(({ label, value }) => (
                        <div key={label}>
                          <dt>{label}</dt>
                          <dd>{value}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : (
                    a.body && <Copy text={a.body} />
                  )}
                  {a.table && (
                    <div
                      className={
                        a.table.columns.length > 2
                          ? "answer-table metrics"
                          : "answer-table"
                      }
                      tabIndex={0}
                      role="region"
                      aria-label={a.headline}
                    >
                      <table aria-label={a.headline}>
                        <thead>
                          <tr>
                            {a.table.columns.map((label) => (
                              <th key={label} scope="col">
                                {label}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {a.table.rows.map(([subject, ...values], row) => (
                            <tr key={row}>
                              <th scope="row">{subject}</th>
                              {values.map((value, column) => (
                                <td key={column}>{value}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
                {a.chart && !a.table && <Chart chart={a.chart} />}
                {a.token &&
                  a.token ===
                    (last?.answer?.active_token ?? last?.answer?.token) && (
                    <div className="actions">
                      {!a.cancelling && (
                        <button
                          disabled={disabled}
                          onClick={() => {
                            revise({
                              token: a.token!,
                              category:
                                a.preview?.find((f) => f.label === "Department")
                                  ?.value ?? "IT",
                              note:
                                a.preview?.find(
                                  (f) => f.label === "Employee note",
                                )?.value ??
                                a.preview?.find((f) => f.label === "Issue")
                                  ?.value ??
                                "",
                              asset: a.preview?.find((f) => f.label === "Asset")
                                ?.value,
                            });
                            navigate("edit");
                          }}
                        >
                          Edit draft
                        </button>
                      )}
                      {(a.cancelling
                        ? ["Confirm cancellation", "Keep ticket"]
                        : ["Confirm", "Cancel"]
                      ).map((v, index) => (
                        <button
                          key={v}
                          disabled={disabled}
                          onClick={() =>
                            submit(
                              v,
                              index === 0 ? "confirm" : "cancel",
                              a.token,
                            )
                          }
                        >
                          {v}
                        </button>
                      ))}
                    </div>
                  )}
                {a.route === "hello" && active.items.length === 1 && (
                  <div
                    className="suggestions"
                    role="group"
                    aria-label="Suggested questions"
                  >
                    {examples.slice(0, 3).map(([name, question, Icon]) => (
                      <button
                        key={name}
                        disabled={disabled}
                        onClick={() => void submit(question)}
                      >
                        <Icon />
                        {name}
                      </button>
                    ))}
                  </div>
                )}
                <Evidence a={a} />
                {turn.recorded && (
                  <small className="archived">
                    Saved answer · {new Date(turn.recorded).toLocaleString()} ·
                    Ask again for current information
                  </small>
                )}
              </article>
            );
          })}
        </div>
      </div>
      {away && (
        <IconButton
          className="jump"
          aria-label="Scroll to bottom"
          hint="Scroll to latest message"
          onClick={() => {
            bottom();
            setAway(false);
          }}
        >
          <ArrowDown />
        </IconButton>
      )}
    </div>
  );
  const composer = (
    <div className="dock">
      {error && (
        <div role="alert">
          {error}{" "}
          {!ready && <button onClick={() => connect()}>Reconnect</button>}
        </div>
      )}
      {busy && (
        <div className="busy" role="status">
          <LoaderCircle />
          {busy}
        </div>
      )}
      {review && !listening && (
        <div className="review" style={{ flexWrap: "wrap" }}>
          Review transcript · {text.length}/1200
          {text.length >= 1100 && (
            <strong>
              {text.length > 1200
                ? "Shorten before sending"
                : "Near message limit"}
            </strong>
          )}
          <button disabled={disabled || text.length >= 1200} onClick={record}>
            Continue dictating
          </button>
          <button
            disabled={disabled}
            onClick={() => {
              setOrigin("typed");
              edit("");
              report("");
            }}
          >
            Discard
          </button>
        </div>
      )}
      <form
        className={home && !listening ? "home-form" : ""}
        onSubmit={(e) => {
          e.preventDefault();
          void submit(text);
        }}
      >
        {listening ? (
          <>
            <Mic />
            <span role="status">
              Listening… <Duration limit={profile?.clipSeconds ?? 90} />
            </span>
            <canvas width="604" height="64" ref={canvas} />
            <IconButton
              type="button"
              aria-label="Cancel recording"

              onClick={() => stop.current?.(false)}
            >
              <X />
            </IconButton>
            <IconButton
              type="button"
              className="primary"
              aria-label="Send recording"
              hint="Stop recording and review"

              onClick={() => stop.current?.(true)}
            >
              <Check />
            </IconButton>
          </>
        ) : (
          <>
            <IconButton
              type="button"
              aria-label="Record question"
              hint={`Start recording · Up to ${profile?.clipSeconds ?? 90} seconds, transcribed by Groq`}

              disabled={disabled || !!text}
              onClick={record}
            >
              <Mic />
            </IconButton>
            <textarea
              aria-label="Ask Orvia"
              rows={1}
              maxLength={review ? undefined : 1200}
              placeholder={
                busy || (home ? "Ask Orvia about HR or IT…" : "Ask Orvia…")
              }
              ref={input}
              value={text}
              readOnly={disabled}
              onChange={(e) => {
                const value = e.target.value;
                if (value.length > 1200 && value.length > text.length) {
                  report("Message limit is 1,200 characters.");
                  return;
                }
                if (!value.trim()) setOrigin("typed");
                edit(value);
              }}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  void submit(text);
                }
              }}
            />
            <IconButton
              type="button"
              aria-label={
                mute ? "Enable spoken replies" : "Mute spoken replies"
              }

              aria-pressed={mute}
              disabled={pending || !!busy}
              onClick={() => preference({ muted: !mute })}
            >
              {mute ? <VolumeX /> : <Volume2 />}
            </IconButton>
            <IconButton
              className="primary"
              disabled={disabled || !text.trim() || text.length > 1200}
              aria-label="Send question"
            >
              <ArrowUp />
            </IconButton>
          </>
        )}
      </form>
    </div>
  );
  const links = [
    ["home", "Home", House],
    ["tickets", "My tickets", Ticket],
    ["knowledge", "Knowledge base", BookOpen],
    ["equipment", "My equipment", Laptop],
  ] as const;
  if (!profile || !ready) {
    if (mode === "authenticated" || mode === "signing")
      return (
        <Login
          brand={<Brand />}
          login={connect}
          busy={mode === "signing"}
          error={error}
        />
      );
    return (
      <div className="loading">
        <Brand />
        {mode === "error" || mode === "expired" ? (
          <>
            <p>{error || "Your session has ended."}</p>
            <button className="solid" onClick={() => void connect()}>
              Reconnect
            </button>
          </>
        ) : (
          <p role="status">
            {process.env.NEXT_PUBLIC_PORTFOLIO === "1"
              ? "Opening the demo… The first visit may take a minute."
              : "Opening your workspace…"}
          </p>
        )}
      </div>
    );
  }
  const title = chat
    ? active?.title || "New conversation"
    : page === "settings"
      ? "Settings"
      : page === "edit"
        ? "Edit ticket"
        : page === "create"
          ? "Create a ticket"
          : links.find(([key]) => key === page)?.[1] || "Home";
  function ask(q: string, hint?: Intent) {
    void submit(q, undefined, undefined, undefined, hint);
  }
  function closeDrawer() {
    toggle(false);
  }
  return (
    <main
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          if (drawer) closeDrawer();
          popup(false);
          stop.current?.(false);
          hush();
        }
      }}
    >
      {drawer && (
        <button
          className="shade"
          tabIndex={-1}
          aria-label="Close menu"
          onClick={closeDrawer}
        />
      )}
      <aside className={drawer ? "shown" : ""}>
        <Brand />
        <button className="new" onClick={() => navigate("chat")}>
          <Plus />
          New conversation
        </button>
        <nav aria-label="Workspace">
          {links.map(([key, label, Icon]) => (
            <button
              key={key}
              aria-current={page === key}
              onClick={() => navigate(key)}
            >
              <Icon />
              {label}
              {key === "tickets" && count > 0 && <b>{count}</b>}
            </button>
          ))}
          <small>Recent</small>
          {chats.length ? (
            chats.map((c) => (
              <button
                key={c.id}
                aria-current={id === c.id}
                onClick={() => navigate("chat/" + c.id)}
              >
                <MessageSquare />
                <span>{c.title}</span>
              </button>
            ))
          ) : (
            <p className="hint">Your conversations will appear here.</p>
          )}
        </nav>
        <button
          className="settings"
          aria-current={page === "settings"}
          onClick={() => navigate("settings")}
        >
          <Settings />
          Settings
        </button>
        <div ref={identity} className="identity">
          <button
            aria-label={
              profile.mode === "demo" ? "Demo employee" : "Employee account"
            }
            aria-expanded={menu}
            onClick={() => popup(!menu)}
          >
            <b>
              {profile.name
                .split(" ")
                .map((s) => s[0])
                .join("")
                .slice(0, 2)}
            </b>
            <span>
              {profile.name}
              <small>
                {profile.mode === "demo" ? "Demo employee" : "Employee"}
              </small>
            </span>
            <ChevronDown />
          </button>
          {menu && (
            <div className="choices">
              {profile.choices.map((who) => (
                <button
                  key={who.owner}
                  aria-pressed={profile.owner === who.owner}
                  onClick={() => {
                    if (who.owner === profile.owner) popup(false);
                    else void connect(who.owner);
                  }}
                >
                  {who.owner} · {who.name}
                  {profile.owner === who.owner && <Check />}
                </button>
              ))}
              <button onClick={() => navigate("settings")}>
                Account settings
              </button>
              {profile.mode === "authenticated" && (
                <button onClick={logout}>Sign out</button>
              )}
            </div>
          )}
        </div>
      </aside>
      <div className="workspace" inert={drawer}>
        <header>
          <IconButton
            className="mobile"
            aria-label="Conversations"
            onClick={() => {
              toggle(true);
            }}
          >
            <Menu />
          </IconButton>
          <strong>
            {process.env.NEXT_PUBLIC_PORTFOLIO === "1" && "Demo · "}
            {title}
          </strong>
          <span role="status" className={online ? "on" : ""}>
            {online ? "Connected" : "Offline"}
          </span>
        </header>
        {home ? (
          <Home
            user={profile}
            go={navigate}
            ask={ask}
            composer={composer}
            data={tickets}
            failed={problem}
          />
        ) : chat ? (
          <>
            {conversation}
            {composer}
          </>
        ) : (
          <div
            key={page === "knowledge" ? profile.tag : route}
            className="screen"
          >
            <div className="sheet inner">
              {page === "tickets" ? (
                <TicketPage
                  go={navigate}
                  ask={ask}
                  refId={refId}
                  tag={profile.tag}
                />
              ) : page === "knowledge" ? (
                <Library docs={docs} refId={refId} go={navigate} ask={ask} />
              ) : page === "equipment" ? (
                <Equipment devices={devices} go={navigate} />
              ) : page === "create" || page === "edit" ? (
                <Draft
                  ask={ask}
                  asset={editing?.asset || refId || undefined}
                  edit={editing}
                />
              ) : (
                <Preferences
                  profile={profile}
                  save={preference}
                  saving={saving}
                  logout={logout}
                />
              )}
              {error && <p role="alert">{error}</p>}
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
