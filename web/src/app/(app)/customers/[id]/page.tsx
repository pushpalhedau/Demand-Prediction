"use client";

import { useParams } from "next/navigation";
import { CustomerPage } from "@/features/customers/customer-page";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  let customer = id;
  try {
    customer = decodeURIComponent(id);
  } catch {
    /* keep the raw segment */
  }
  return <CustomerPage id={customer} />;
}
