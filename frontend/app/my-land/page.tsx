import type { Metadata } from "next";
import { MyLandWorkspace } from "@/features/my-land/MyLandWorkspace";

export const metadata: Metadata = {
  title: "My Land",
  description: "Draw your field boundaries on satellite imagery of Kyrgyzstan and get geodesic area measurements. Fields are saved only on your device.",
};

export default function Page() {
  return <MyLandWorkspace />;
}
