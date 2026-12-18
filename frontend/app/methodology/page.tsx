import type { Metadata } from "next";
import { MethodologyPage } from "@/features/methodology/MethodologyPage";

export const metadata: Metadata = { title: "Methodology" };
export default function Page() {
  return <MethodologyPage />;
}
