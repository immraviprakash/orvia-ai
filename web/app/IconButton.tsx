import {
  useRef,
  useState,
  useEffect,
  useId,
  useLayoutEffect,
  type ComponentProps,
} from "react";
import { createPortal } from "react-dom";

type Props = Omit<ComponentProps<"button">, "title"> & {
  "aria-label": string;
  hint?: string;
};
export function IconButton({ hint, ...props }: Props) {
  const anchor = useRef<HTMLButtonElement>(null),
    tip = useRef<HTMLDivElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const [open, show] = useState(false);
  const id = useId(),
    label = props["aria-label"];
  function close() {
    clearTimeout(timer.current);
    show(false);
  }
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    if (!open) return;
    const dismiss = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", dismiss, true);
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("keydown", dismiss, true);
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [open]);
  useLayoutEffect(() => {
    const t = tip.current,
      b = anchor.current;
    if (!t || !b) return;
    const r = b.getBoundingClientRect();
    const center = r.left + r.width / 2;
    const x = Math.max(
      8,
      Math.min(center - t.offsetWidth / 2, innerWidth - t.offsetWidth - 8),
    );
    const above = r.top >= t.offsetHeight + 16;
    t.style.left = x + "px";
    t.style.top = (above ? r.top - t.offsetHeight - 8 : r.bottom + 8) + "px";
    t.dataset.side = above ? "above" : "below";
    t.style.setProperty(
      "--pointer",
      Math.max(10, Math.min(center - x, t.offsetWidth - 10)) + "px",
    );
  }, [open, hint, label]);
  return (
    <>
      <button
        {...props}
        ref={anchor}
        aria-describedby={open ? id : undefined}
        onPointerEnter={(e) => {
          if (e.pointerType === "mouse" && !props.disabled)
            timer.current = window.setTimeout(() => show(true), 300);
        }}
        onPointerLeave={close}
        onPointerDown={close}
        onBlur={close}
        onFocus={(e) => {
          if (e.currentTarget.matches(":focus-visible")) show(true);
        }}
        onClick={(e) => {
          close();
          props.onClick?.(e);
        }}
      />
      {open &&
        !props.disabled &&
        createPortal(
          <div id={id} ref={tip} role="tooltip" className="tip">
            {hint || label}
          </div>,
          document.body,
        )}
    </>
  );
}
