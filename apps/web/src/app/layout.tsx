import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AuthProvider } from "@/components/auth";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Nexus Research", template: "%s · Nexus Research" },
  description: "Autonomous multi-agent research with verifiable citations.",
};

// Applied before paint to avoid a light/dark flash; reads only the user's theme preference.
const themeScript = `try{var t=localStorage.getItem("nexus-theme")||"system";var d=t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.classList.toggle("dark",d)}catch(e){}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
