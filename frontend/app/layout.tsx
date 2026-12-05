import type { Metadata } from "next";
import "./globals.css";
import { AppProvider } from "@/components/AppProvider";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "FAMILY AI — ოჯახის ავტონომიური შოპინგი",
  description: "ქართული ოჯახის AI შოპინგ აგენტი: ბიუჯეტი, უსაფრთხოება, ავტონომიური შესყიდვა.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ka">
      <body>
        <AppProvider>
          <AppShell>{children}</AppShell>
        </AppProvider>
      </body>
    </html>
  );
}
