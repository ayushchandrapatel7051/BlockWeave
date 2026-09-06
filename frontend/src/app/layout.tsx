import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Orbitron } from "next/font/google";
import "../styles/globals.css";
import AppLayout from "@/components/layout/AppLayout";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
});

const orbitron = Orbitron({
  subsets: ["latin"],
  variable: "--font-orbitron",
});

export const metadata: Metadata = {
  title: "Blockchain Intelligence | VASP Attribution System",
  description: "Automated attribution of unknown cryptocurrency wallets to Virtual Asset Service Providers (VASPs)",
  keywords: ["blockchain", "cryptocurrency", "VASP", "law enforcement", "investigation"],
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body
        className={`${inter.variable} ${jetbrainsMono.variable} ${orbitron.variable} font-sans`}
      >
        <AppLayout>{children}</AppLayout>
      </body>
    </html>
  );
}
