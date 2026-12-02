"use client";

import { useParams } from "next/navigation";
import { StorePage } from "@/features/store/store-page";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  let store = id;
  try {
    store = decodeURIComponent(id);
  } catch {
    /* keep the raw segment */
  }
  return <StorePage id={store} />;
}
