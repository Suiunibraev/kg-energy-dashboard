import path from "node:path";
import type { NextConfig } from "next";

// The farmer app's web files: My Land only, exported as plain files that the phone app carries with it
// (docs/MOBILE_APP.md). Built with `npm run build:farmer-app`; the website never uses this config.
const api = process.env.NEXT_PUBLIC_API_URL;
if (!api) {
  // There is no same-origin rewrite inside the app, so a build without an address could never analyze a field.
  throw new Error("Set NEXT_PUBLIC_API_URL to the DALA backend address before building the farmer app.");
}
// These values are fixed inside an installed app; unlike the website, a redeploy cannot correct them.
const { protocol, hostname } = new URL(api);
if (protocol !== "https:" && !["localhost", "127.0.0.1"].includes(hostname)) {
  throw new Error(`The farmer app sends field boundaries, so NEXT_PUBLIC_API_URL must start with https:// (got ${api}).`);
}
if (process.env.NEXT_PUBLIC_LAND_SYNC === "1") {
  throw new Error("Cloud copy (NEXT_PUBLIC_LAND_SYNC=1) does not work in the farmer app yet: see APP-07 in docs/KNOWN_ISSUES.md.");
}

const nextConfig: NextConfig = {
  output: "export",
  reactStrictMode: true,
  devIndicators: false,
  // The screens, styles and packages live in the parent folder (frontend/).
  turbopack: {
    root: path.resolve(__dirname, ".."),
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
};

export default nextConfig;
