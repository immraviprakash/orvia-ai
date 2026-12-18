import { Sun, Moon, Monitor, Check, LogOut } from "lucide-react";
import type { Profile } from "./Workspace";

export type Choices = Pick<Profile, "appearance" | "muted" | "readTyped">;

export function applyTheme(mode: Choices["appearance"]) {
  document.documentElement.dataset.theme = mode;
  if (process.env.NEXT_PUBLIC_PORTFOLIO === "1") return;
  try {
    localStorage.setItem("orvia.appearance", mode);
  } catch {
    /* Private browsing */
  }
}

const cards = [
  ["light", "Light", Sun],
  ["dark", "Dark", Moon],
  ["system", "System", Monitor],
] as const;
export function Preferences({
  profile,
  save,
  logout,
  saving,
}: {
  profile: Profile;
  save: (patch: Partial<Choices>) => void;
  logout: () => void;
  saving: boolean;
}) {
  const demo = profile.mode === "demo";
  return (
    <div className="preferences">
      <h1>Settings</h1>
      <h2>Account</h2>
      <div className="panel person">
        <span aria-hidden="true">
          {profile.name
            .trim()
            .split(/\s+/)
            .map((s) => s[0])
            .join("")
            .slice(0, 2)
            .toUpperCase()}
        </span>
        <div>
          <strong>{profile.name}</strong>
          <small>
            {profile.owner} · {demo ? "Demo employee" : "Employee"}
          </small>
        </div>
      </div>
      <fieldset>
        <legend>Appearance</legend>
        <div className="themes">
          {cards.map(([mode, label, Icon]) => (
            <label key={mode}>
              <input
                type="radio"
                name="theme"
                value={mode}
                checked={profile.appearance === mode}
                onChange={() => save({ appearance: mode })}
              />
              <span className={"mini " + mode} aria-hidden="true">
                <i />
                <i />
              </span>
              <span className="theme-name">
                <Icon />
                {label}
                <Check />
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <h2>Voice preferences</h2>
      <div className="panel pref">
        {(
          [
            [
              "Spoken replies",
              "Read replies to voice questions aloud.",
              !profile.muted,
              { muted: !profile.muted },
            ],
            [
              "Read typed answers",
              "Read replies to typed questions aloud.",
              profile.readTyped,
              { readTyped: !profile.readTyped },
            ],
          ] as const
        ).map(([label, desc, checked, patch]) => (
          <div className="setting-line" key={label}>
            <div>
              {label}
              <small>{desc}</small>
            </div>
            <button
              role="switch"
              aria-checked={checked}
              aria-label={label}
              disabled={saving}
              onClick={() => save(patch)}
            >
              <span />
            </button>
          </div>
        ))}
      </div>
      <h2>Session</h2>
      {demo ? (
        <p>
          These accounts are fictional. Switch employees from the account menu.
        </p>
      ) : (
        <button className="signout" onClick={logout}>
          <LogOut />
          Sign out
        </button>
      )}
    </div>
  );
}
