import type { Metadata } from "next";
import { Experience } from "@/features/Experience";

export const metadata: Metadata = { title: "Dashboard" };

// Direct entry for returning visitors: skips the story and opens the Overview.
export default function Dashboard() {
  return <Experience initial="overview" />;
}
