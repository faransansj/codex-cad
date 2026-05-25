import type { Metadata } from "next";
import "./styles.css";

export const metadata: Metadata = {
  title: "CAD Web Harness",
  description: "Local build123d CAD generation harness",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

