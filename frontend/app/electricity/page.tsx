import type { Metadata } from "next";
import { ElectricityPage } from "@/features/electricity/ElectricityPage";

export const metadata: Metadata = { title: "Electricity" };
export default function Page() {
  return <ElectricityPage />;
}
