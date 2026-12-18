import type { Metadata } from "next";
import { WaterPage } from "@/features/water/WaterPage";

export const metadata: Metadata = { title: "Water & Agriculture" };
export default function Page() {
  return <WaterPage />;
}
