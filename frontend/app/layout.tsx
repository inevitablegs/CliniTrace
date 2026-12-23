import type { Metadata, Viewport } from "next";
import { Header } from "@/components/Header";
import { ToastProvider } from "@/components/Toast";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

export const metadata: Metadata = {
  title: "CliniTrace",
  description: "Source-grounded patient summaries for clinicians (prototype, synthetic data).",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen text-slate-900 antialiased dark:text-slate-100">
        <SessionProvider>
          <ToastProvider>
            <Header />
            <main>{children}</main>
          </ToastProvider>
        </SessionProvider>
      </body>
    </html>
  );
}
