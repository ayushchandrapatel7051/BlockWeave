import type { Metadata } from "next";
import localFont from "next/font/local";
import "../styles/globals.css";
import AppLayout from "@/components/layout/AppLayout";

const inter = localFont({
  src: "./fonts/Inter.ttf",
  weight: "100 900",
  variable: "--font-inter",
});

const jetbrainsMono = localFont({
  src: "./fonts/JetBrainsMono.ttf",
  weight: "100 800",
  variable: "--font-jetbrains-mono",
});

const orbitron = localFont({
  src: "./fonts/Orbitron.ttf",
  weight: "400 900",
  preload: false,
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
