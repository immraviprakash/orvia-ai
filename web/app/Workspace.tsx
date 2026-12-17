import { memo, useState, useEffect, type ReactNode } from "react";
import {
  ArrowUpRight,
  Calendar,
  Plane,
  Gift,
  Shield,
  Laptop,
  Ticket,
  Eye,
  EyeOff,
  Search,
  ChevronRight,
  ArrowLeft,
  Plus,
} from "lucide-react";
import { IconButton } from "./IconButton";

export type Profile = {
  mode: "demo" | "authenticated";
  tag: string;
  owner: string;
  name: string;
  email?: string;
  muted: boolean;
  appearance: 'light' | 'dark' | 'system';
  readTyped: boolean;
  expiry: number;
  clipSeconds: number;
  live: boolean;
  choices: { owner: string; name: string }[];
};
export type Doc = {
  id: string;
  title: string;
  section: string;
  version: number;
  effective: string;
  anchor: string;
  body: string;
};
export type Device = {
  asset: string;
  model: string;
  kind: string;
  warranty?: string;
};
export type Support = {
  reference: number;
  status: string;
  category: string;
  subject: string;
  summary: string;
  created?: string;
  cancelled?: string;
};
export type Intent = {
  section?: string;
  asset?: string;
  draft?: "IT" | "HR";
  cancel_ref?: number;
  edit_token?: string;
  inventory?: boolean;
};
type Go = (page: string) => void;
type Ask = (q: string, hint?: Intent) => void;

export const Wave = memo(function Wave() {
  return (
    <svg
      className="wave"
      viewBox="0 0 630 190"
      aria-hidden="true"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id="ribbon">
          <stop stopColor="#8653ff" stopOpacity="0" />
          <stop offset=".27" stopColor="#9677ff" stopOpacity=".36" />
          <stop offset=".57" stopColor="#3910ff" />
          <stop offset=".83" stopColor="#6a41ff" stopOpacity=".58" />
          <stop offset="1" stopColor="#ab92ff" stopOpacity="0" />
        </linearGradient>
      </defs>
      {Array.from({ length: 30 }, (_, i) => {
        const a = i / 29;
        const d = `M0 ${120 + a * 87} C130 ${16 + a * 114} 159 ${210 + a * 39} 318 ${93 - a * 11} C${437 - a * 34} ${-32 + a * 110} 521 ${-1 + a * 150} 630 ${80 - a * 14}`;
        return (
          <path
            key={i}
            fill="none"
            stroke="url(#ribbon)"
            strokeWidth=".72"
            opacity={0.86 - a * 0.39}
            d={d}
          />
        );
      })}
      {Array.from({ length: 26 }, (_, i) => {
        const a = i / 25;
        const d = `M40 ${85 + a * 60} C186 ${-32 + a * 99} 197 ${133 - a * 39} 323 ${88 - a * 6} C430 ${80 + a * 81} 495 ${178 - a * 135} 612 ${58 + a * 108}`;
        return (
          <path
            key={i}
            fill="none"
            stroke="url(#ribbon)"
            strokeWidth=".65"
            opacity={0.55 - a * 0.38}
            d={d}
          />
        );
      })}
    </svg>
  );
});

export function Login({
  brand,
  login,
  error,
  busy,
}: {
  brand: ReactNode;
  login: (u: string, p: string) => void;
  error: string;
  busy: boolean;
}) {
  const [show, set] = useState(false);
  return (
    <div className="login">
      <Wave />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          login(String(data.get("username")), String(data.get("password")));
        }}
      >
        {brand}
        <h1>Sign in to Orvia</h1>
        <label>
          Work email or employee ID
          <input
            name="username"
            required
            maxLength={200}
            autoComplete="username"
          />
        </label>
        <label>
          Password
          <div>
            <input
              type={show ? "text" : "password"}
              name="password"
              autoComplete="current-password"
              required
              maxLength={256}
            />
            <IconButton
              type="button"
              aria-label={show ? "Hide password" : "Show password"}
              onClick={() => set(!show)}
            >
              {show ? <EyeOff /> : <Eye />}
            </IconButton>
          </div>
        </label>
        {error && <p role="alert">{error}</p>}
        <button className="solid" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
function Rows({ data, go }: { data: Support[]; go: Go }) {
  return (
    <div className="rows">
      {data.map((t) => (
        <button key={t.reference} onClick={() => go("tickets/" + t.reference)}>
          <span>#{t.reference}</span>
          <strong>{t.subject}</strong>
          <em data-status={t.status}>{t.status}</em>
        </button>
      ))}
    </div>
  );
}
export function Home({
  user,
  go,
  ask,
  composer,
  data,
  failed,
}: {
  user: Profile;
  go: Go;
  ask: Ask;
  composer: ReactNode;
  data: Support[] | null;
  failed: boolean;
}) {
  const [hour, set] = useState(() => new Date().getHours());
  useEffect(() => {
    const t = setInterval(() => set(new Date().getHours()), 60000);
    return () => clearInterval(t);
  }, []);
  const groups = [
    [
      "HR assistance",
      [
        [
          Calendar,
          "Check leave balance",
          () => ask("How many paid leave days do I have left?"),
        ],
        [
          Plane,
          "Plan time off",
          () =>
            ask(
              "What are my options for planning annual leave before year-end?",
            ),
        ],
        [Gift, "Explore benefits", () => go("knowledge/HR")],
      ],
    ],
    [
      "IT support",
      [
        [
          Shield,
          "Troubleshoot VPN",
          () => ask("How do I troubleshoot VPN access?"),
        ],
        [Laptop, "View my equipment", () => go("equipment")],
        [Ticket, "Create a ticket", () => go("create")],
      ],
    ],
  ] as const;
  return (
    <div className="screen">
      <div className="sheet home">
        <div className="greet">
          <Wave />
          <h1>
            Good {hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening"},{" "}
            {user.name.split(" ")[0]}
          </h1>
          <p>How can I help you at work today?</p>
        </div>
        {composer}
        <div className="shortcuts">
          {groups.map(([title, links]) => (
            <section key={title}>
              <h2>{title}</h2>
              {links.map(([Icon, label, action]) => (
                <button key={label} onClick={action}>
                  <i>
                    <Icon />
                  </i>
                  {label}
                  <ArrowUpRight />
                </button>
              ))}
            </section>
          ))}
        </div>
        <div className="rowtitle">
          <h2>Recent tickets</h2>
          <button onClick={() => go("tickets")}>
            View all <ArrowUpRight />
          </button>
        </div>
        {failed ? (
          <div className="empty">Tickets are temporarily unavailable.</div>
        ) : !data ? (
          <div role="status">Loading tickets…</div>
        ) : data.length ? (
          <Rows data={data.slice(0, 2)} go={go} />
        ) : (
          <div className="empty">
            <Ticket />
            <div>
              <strong>No tickets yet</strong>
              <small>Your support requests will appear here.</small>
            </div>
            <button onClick={() => go("create")}>
              <Plus />
              Create a ticket
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
function date(value: string) {
  return new Date(value).toLocaleDateString("en-GB", { dateStyle: "medium" });
}

// Presentation only. Keys are the indexed section IDs used by citations.
const sectionNames: Record<string, string> = {
  "HR01-1.1": "Annual leave entitlement",
  "HR01-4.2": "Carry-forward limits and year-end expiry",
  "HR02-2.1": "Working from home and manager approval",
  "HR03-1.1": "Pay during approved annual leave",
  "HR03-1.2": "Requesting annual leave and extra days",
  "HR03-1.3": "Leave extensions and unpaid time off",
  "HR03-1.4": "Cash payments for unused leave",
  "HR04-1.1": "Reporting sick leave",
  "HR04-1.2": "Notifying your manager of emergency leave",
  "HR04-1.3": "Public holidays and annual leave",
  "HR05-1.1": "Recording attendance and reporting delays",
  "HR05-1.2": "Probation reviews",
  "HR05-1.3": "Business expense reimbursement",
  "IT01-3.1": "Resolving VPN error 809",
  "IT02-1.2": "Replacing a damaged laptop",
  "IT03-2.3": "Password resets and lost authenticators",
  "IT04-1.1": "Requesting software installation",
  "IT04-1.2": "Escalating an unresolved IT issue",
};

function heading(d: Doc) {
  return sectionNames[d.id] ?? d.title;
}

function PolicyMeta({ doc }: { doc: Doc }) {
  const department = doc.id.slice(0, 2);
  return (
    <span className="policy-meta">
      <span className="dept" data-kind={department}>
        {department}
      </span>
      {doc.title} · Section {doc.section}
    </span>
  );
}

export function Library({
  docs,
  go,
  ask,
  refId,
}: {
  docs: Doc[];
  go: Go;
  ask: Ask;
  refId: string;
}) {
  const [query, set] = useState("");
  const selected = docs.find((d) => d.id === refId);
  const [kind, filter] = useState(refId === "HR" ? "HR" : "");
  useEffect(() => {
    if (selected) document.querySelector<HTMLElement>(".reader h1")?.focus();
  }, [selected]);
  if (selected)
    return (
      <>
        <button className="back" onClick={() => go("knowledge")}>
          <ArrowLeft /> Back to results
        </button>
        <article className="reader">
          <PolicyMeta doc={selected} />
          <h1 tabIndex={-1}>{heading(selected)}</h1>
          <p className="sub">
            Version {selected.version} · Effective {date(selected.effective)}
          </p>
          <p className="passage">{selected.body}</p>
        </article>
        <button
          className="solid"
          onClick={() =>
            ask("Explain " + selected.title + ", section " + selected.section, {
              section: selected.id,
            })
          }
        >
          Ask Orvia about this <ArrowUpRight />
        </button>
      </>
    );
  const list = docs.filter(
    (d) =>
      d.id.startsWith(kind) &&
      [heading(d), d.title, d.body, d.id, "Section " + d.section]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  return (
    <>
      <h1>Knowledge base</h1>
      <div className="filters">
        <label>
          <Search />
          <input
            type="search"
            aria-label="Search policies"
            placeholder="Search policies"
            value={query}
            onChange={(e) => set(e.target.value)}
          />
        </label>
        <select
          aria-label="Department"
          value={kind}
          onChange={(e) => filter(e.target.value)}
        >
          <option value="">All departments</option>
          <option>HR</option>
          <option>IT</option>
        </select>
      </div>
      <p role="status" className="result-count">
        {list.length} {list.length === 1 ? "section" : "sections"}
        {query.trim() || kind ? " found" : ""}
      </p>
      {list.map((d) => (
        <button
          className="document"
          key={d.id}
          onClick={() => go("knowledge/" + d.id)}
        >
          <span className="section-info">
            <strong>{heading(d)}</strong>
            <PolicyMeta doc={d} />
            <small>{d.body}</small>
          </span>
          <ChevronRight />
        </button>
      ))}
      {!list.length && (
        <div className="empty">
          <div>
            <strong>No matching sections</strong>Try another keyword or
            department.
          </div>
          <button
            onClick={() => {
              set("");
              filter("");
            }}
          >
            Clear filters
          </button>
        </div>
      )}
    </>
  );
}

export function Equipment({ devices, go }: { devices: Device[]; go: Go }) {
  return (
    <>
      <h1>My equipment</h1>
      {devices.map((d) => (
        <div className="panel" key={d.asset}>
          <h2>{d.model}</h2>
          <p>
            {d.kind} · {d.asset}
          </p>
          {d.warranty && <p>Warranty until {date(d.warranty)}</p>}
          <button className="link" onClick={() => go("create/" + d.asset)}>
            Report an issue <ArrowUpRight />
          </button>
        </div>
      ))}
      {!devices.length && (
        <div className="empty">No equipment is listed for your account.</div>
      )}
    </>
  );
}
export function TicketPage({
  go,
  ask,
  refId,
  tag,
}: {
  go: Go;
  ask: Ask;
  refId: string;
  tag: string;
}) {
  const [query, set] = useState(""),
    [status, filter] = useState(""),
    [before, cursor] = useState(0);
  const [data, load] = useState<{ items: Support[]; more: boolean } | null>(
    null,
  );
  const [problem, error] = useState("");
  useEffect(() => {
    const c = new AbortController();
    const t = setTimeout(
      () => {
        fetch(
          "/api/tickets" +
            (refId
              ? "/" + encodeURIComponent(refId)
              : "?" +
                new URLSearchParams({ query, status, before: String(before) })),
          { headers: { "x-session-tag": tag }, signal: c.signal },
        )
          .then(async (r) => {
            if (r.status === 401) window.dispatchEvent(new Event("expired"));
            if (!r.ok)
              throw Error(
                r.status === 404
                  ? "Ticket unavailable."
                  : "Unable to load tickets. Please try again.",
              );
            const result = await r.json();
            if (!c.signal.aborted) {
              error("");
              load(refId ? { items: [result], more: false } : result);
            }
          })
          .catch((e) => {
            if (!c.signal.aborted) error(e.message);
          });
      },
      query ? 180 : 0,
    );
    return () => {
      clearTimeout(t);
      c.abort();
    };
  }, [tag, refId, query, status, before]);
  const item = data?.items[0];
  if (problem) return <p role="alert">{problem}</p>;
  if (refId)
    return !item ? (
      <p role="status">Loading ticket…</p>
    ) : (
      <>
        <button className="back" onClick={() => go("tickets")}>
          <ArrowLeft /> My tickets
        </button>
        <h1>
          #{item.reference} · {item.subject}
        </h1>
        <p>
          {item.category} · {item.status}
        </p>
        <div className="panel ticketdetail">
          {item.summary
            .split(
              / (?=(?:Department|Issue|Troubleshooting|Asset|Outcome|Priority|Employee note|Business impact) — )/,
            )
            .map((line, i) => (
              <p key={i}>{line}</p>
            ))}
        </div>
        <h2>History</h2>
        <p>
          Submitted{" "}
          {item.created
            ? new Date(item.created).toLocaleString()
            : "· date not recorded"}
        </p>
        {item.cancelled && (
          <p>Cancelled {new Date(item.cancelled).toLocaleString()}</p>
        )}
        {item.status === "Open" && (
          <button
            className="solid"
            onClick={() =>
              ask("Cancel ticket #" + item.reference, {
                cancel_ref: item.reference,
              })
            }
          >
            Review cancellation
          </button>
        )}
      </>
    );
  return (
    <>
      <div className="rowtitle">
        <h1>My tickets</h1>
        <button onClick={() => go("create")}>
          <Plus />
          Create a ticket
        </button>
      </div>
      <div className="filters">
        <label>
          <Search />
          <input
            aria-label="Search tickets"
            placeholder="Search tickets"
            value={query}
            onChange={(e) => {
              set(e.target.value);
              cursor(0);
            }}
          />
        </label>
        <select
          aria-label="Ticket status"
          value={status}
          onChange={(e) => {
            filter(e.target.value);
            cursor(0);
          }}
        >
          <option value="">All statuses</option>
          {[
            "Open",
            "Submitted",
            "In progress",
            "Resolved",
            "Closed",
            "Cancelled",
          ].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </div>
      {!data ? (
        <p role="status">Loading tickets…</p>
      ) : item ? (
        <Rows data={data.items} go={go} />
      ) : (
        <div className="empty">
          {query || status
            ? "No matching tickets."
            : "You have no tickets yet."}
        </div>
      )}
      {data?.more && (
        <button
          className="link"
          onClick={() => cursor(data.items.at(-1)!.reference)}
        >
          Older tickets
        </button>
      )}
      {!!before && (
        <button className="link" onClick={() => cursor(0)}>
          Latest tickets
        </button>
      )}
    </>
  );
}

export function Draft({
  ask,
  asset,
  edit,
}: {
  ask: Ask;
  asset?: string;
  edit?: { token: string; category: string; note: string };
}) {
  return (
    <>
      <h1>{edit ? "Edit ticket" : "Create a ticket"}</h1>
      <p className="sub">
        {asset ? "Report an issue with " + asset + ". " : ""}Review the draft
        before submitting. Leave out personal details and passwords.
      </p>
      <form
        className="draft"
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          const draft = (data.get("category") ?? "IT") as "IT" | "HR";
          const q = String(data.get("note")).trim();
          if (q) ask(q, { draft, asset, edit_token: edit?.token });
        }}
      >
        <label>
          Department
          <select
            name="category"
            defaultValue={edit?.category ?? "IT"}
            disabled={!!asset}
          >
            <option>IT</option>
            <option>HR</option>
          </select>
        </label>
        <label>
          Describe the issue
          <textarea
            rows={5}
            required
            maxLength={300}
            name="note"
            defaultValue={edit?.note}
            placeholder="What happened? Include any steps you tried and how it affects your work."
          />
        </label>
        <button className="solid">
          Review draft <ArrowUpRight />
        </button>
      </form>
    </>
  );
}
