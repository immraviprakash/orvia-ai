import "@fontsource-variable/inter/index.css";
import "./style.css";
import "./workspace.css";
import "./appearance.css";
export const metadata = {
  title: "Orvia · HR & IT",
  icons: { icon: "/Orvia-Logo.png" },
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        {process.env.NEXT_PUBLIC_PORTFOLIO !== "1" && <script
          dangerouslySetInnerHTML={{
            __html: `try{var mode=localStorage.getItem("orvia.appearance");if(["light","dark","system"].includes(mode))document.documentElement.dataset.theme=mode}catch{}`,
          }}
        />}
      </head>
      <body>{children}</body>
    </html>
  );
}
