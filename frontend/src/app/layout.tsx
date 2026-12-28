import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import "./globals.css";
import "./marketing.css";
import "./support.css";
import "./billing.css";
import "./enterprise.css";
import "./localization.css";
import "./sourcing.css";
import { AuthProvider } from "@/lib/auth";
import { LocaleProvider } from "@/components/LocaleProvider";
import { Navbar } from "@/components/Navbar";
import { Footer } from "@/components/Footer";
import { PwaProvider } from "@/components/PwaProvider";
import { ConsentBanner } from "@/components/ConsentBanner";
import { MainShell } from "@/components/MainShell";
import { ThemeProvider } from "@/components/ThemeProvider";
import { MobileNavigation } from "@/components/MobileNavigation";
import { CommandPalette } from "@/components/CommandPalette";
import { WhatsAppContact } from "@/components/WhatsAppContact";
import { privateRobots, siteOrigin } from "@/lib/seo";

const geist = localFont({
  src: "./fonts/geist-latin.woff2", weight: "100 900", display: "swap",
  variable: "--font-geist-loaded",
});
const geistMono = localFont({
  src: "./fonts/geist-mono-latin.woff2", weight: "100 900", display: "swap",
  variable: "--font-geist-mono-loaded", preload: false,
});

// Set the initial theme before paint, including in installed PWA windows.
const themeBootstrap = `try{var p=localStorage.getItem("agroverse:theme");document.documentElement.dataset.theme=p==="dark"||(p!=="light"&&matchMedia("(prefers-color-scheme: dark)").matches)?"dark":"light"}catch(e){}`;

export const metadata: Metadata = {
  title: "AGROVERSE AI — Agricultural Trade & B2B Sourcing",
  description: "Discover agricultural suppliers, research trade markets and manage bulk sourcing requests in one workspace.",
  robots: privateRobots,
  ...(siteOrigin() ? { metadataBase: new URL(siteOrigin()!) } : {}),
  manifest: "/manifest.webmanifest",
  other: {
    "page-type": "software",
    "site-kind": "software",
  },
  icons: {
    icon: [
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" }],
  },
};

export const viewport: Viewport = {
  themeColor: "#f7f6f1",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      data-type="software"
      data-kind="software"
      className={`h-full antialiased ${geist.variable} ${geistMono.variable}`}
    >
      <head><script dangerouslySetInnerHTML={{ __html: themeBootstrap }} /></head>
      <body className="flex min-h-full flex-col bg-canvas text-ink">
        <a href="#main-content" className="skip-link">
          Skip to main content
        </a>
        <ThemeProvider><AuthProvider><LocaleProvider>
          <PwaProvider>
            <Navbar />
            <MainShell>{children}</MainShell>
            <Footer />
            <MobileNavigation />
            <CommandPalette />
            <WhatsAppContact />
          </PwaProvider>
          <ConsentBanner />
        </LocaleProvider></AuthProvider></ThemeProvider>
      </body>
    </html>
  );
}
