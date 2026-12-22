import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  // Test identifier. It becomes permanent once the app is uploaded to App Store Connect: choose the final one first.
  appId: "kg.dala.farmer.test",
  appName: "DALA",
  webDir: "../frontend/farmer-app/out",
  // No server.url: the app must open from its own files, with no connection.
  backgroundColor: "#06090d",
};

export default config;
