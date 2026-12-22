import path from "node:path";
import type { NextConfig } from "next";

// The farmer app's web files: My Land only, exported as plain files that the phone app carries with it
// (docs/MOBILE_APP.md). Built with `npm run build:farmer-app`; the website never uses this config.
if (!process.env.NEXT_PUBLIC_API_URL) {
  // There is no same-origin rewrite inside the app, so a build without an address could never analyze a field.
  throw new Error("Set NEXT_PUBLIC_API_URL to the DALA backend address before building the farmer app.");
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
