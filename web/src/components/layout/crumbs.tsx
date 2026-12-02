"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Skeleton } from "@/components/ui/skeleton";
import { navForPath } from "@/lib/nav";
import { usePresentation } from "@/lib/session";
import { useCustomerDetail } from "@/lib/customers";
import { useStoreDetail } from "@/lib/stores";

const STORE_PAGE = /^\/regional\/([^/]+)\/?$/;
const CUSTOMER_PAGE = /^\/customers\/([^/]+)\/?$/;

/** The store's name for the last crumb; the name arrives with the page's own data, so this costs no extra request. */
function StoreName({ id }: { id: string }) {
  const detail = useStoreDetail(id);
  return <>{detail.data?.store.dealer_name ?? ""}</>;
}

function CustomerName({ id }: { id: string }) {
  const detail = useCustomerDetail(id);
  return <>{detail.data?.customer.name ?? ""}</>;
}

/** Home › the module › (on a store's or a customer's own page) the store or customer. */
export function Crumbs() {
  const { t } = usePresentation();
  const pathname = usePathname();
  const current = navForPath(pathname);
  const customerRaw = CUSTOMER_PAGE.exec(pathname)?.[1];
  const raw = STORE_PAGE.exec(pathname)?.[1] ?? customerRaw;
  let store: string | null = null;
  if (raw) {
    try {
      store = decodeURIComponent(raw);
    } catch {
      store = raw;
    }
  }
  return (
    <Breadcrumb>
      <BreadcrumbList>
        <BreadcrumbItem>
          <BreadcrumbLink asChild>
            <Link href="/">{t("app.home")}</Link>
          </BreadcrumbLink>
        </BreadcrumbItem>
        <BreadcrumbSeparator />
        <BreadcrumbItem>
          {store && current ? (
            <BreadcrumbLink asChild>
              <Link href={current.href}>{t(current.key)}</Link>
            </BreadcrumbLink>
          ) : (
            <BreadcrumbPage>{current ? t(current.key) : ""}</BreadcrumbPage>
          )}
        </BreadcrumbItem>
        {store && (
          <>
            <BreadcrumbSeparator />
            <BreadcrumbItem>
              <BreadcrumbPage className="max-w-[16rem] truncate sm:max-w-[28rem]">
                <Suspense fallback={<Skeleton className="inline-block h-4 w-32 align-middle" />}>
                  {customerRaw ? <CustomerName id={store} /> : <StoreName id={store} />}
                </Suspense>
              </BreadcrumbPage>
            </BreadcrumbItem>
          </>
        )}
      </BreadcrumbList>
    </Breadcrumb>
  );
}
