"use client";

import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { usePresentation } from "@/lib/session";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";

export interface Column<T> {
  key: string;
  header: string;
  cell: (row: T) => ReactNode;
  /** Provide to make the column sortable. */
  sort?: (row: T) => number | string | null | undefined;
  align?: "left" | "right";
  className?: string;
}

/** A sortable table over rows already in memory. Numbers align right and use tabular figures. */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  initialSort,
  pageSize,
  total,
}: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T, index: number) => string;
  initialSort?: { key: string; dir: "asc" | "desc" };
  /** Show this many rows at a time with Previous / Next. Sorting applies to every row, then the page is cut. */
  pageSize?: number;
  /** How many rows exist in all when `rows` holds only the first part of them. */
  total?: number;
}) {
  const { t } = usePresentation();
  const [sort, setSort] = useState(initialSort ?? null);
  const [page, setPage] = useState(0);

  const sorted = useMemo(() => {
    const column = columns.find((c) => c.key === sort?.key);
    if (!sort || !column?.sort) return rows;
    const value = column.sort;
    const dir = sort.dir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const x = value(a);
      const y = value(b);
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return (x < y ? -1 : 1) * dir;
    });
  }, [rows, columns, sort]);

  const pages = pageSize ? Math.max(1, Math.ceil(sorted.length / pageSize)) : 1;
  const current = Math.min(page, pages - 1);
  const visible = pageSize ? sorted.slice(current * pageSize, (current + 1) * pageSize) : sorted;

  return (
    <div className="rounded-lg border">
      <Table>
        <TableHeader className="bg-muted/50">
          <TableRow className="hover:bg-transparent">
            {columns.map((c) => {
              const active = sort?.key === c.key;
              const Icon = !active ? ChevronsUpDown : sort.dir === "asc" ? ArrowUp : ArrowDown;
              return (
                <TableHead
                  key={c.key}
                  className={cn("h-10 text-xs font-medium whitespace-nowrap", c.align === "right" && "text-right", c.className)}
                  aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}
                >
                  {c.sort ? (
                    <button
                      type="button"
                      className={cn("hover:text-foreground inline-flex items-center gap-1", c.align === "right" && "flex-row-reverse")}
                      onClick={() => {
                        setSort(active && sort.dir === "desc" ? { key: c.key, dir: "asc" } : { key: c.key, dir: "desc" });
                        setPage(0);
                      }}
                    >
                      {c.header}
                      <Icon className={cn("size-3.5", active ? "text-foreground" : "text-muted-foreground/60")} aria-hidden />
                    </button>
                  ) : (
                    c.header
                  )}
                </TableHead>
              );
            })}
          </TableRow>
        </TableHeader>
        <TableBody>
          {visible.map((row, i) => (
            <TableRow key={rowKey(row, i)}>
              {columns.map((c) => (
                <TableCell key={c.key} className={cn("py-2.5 text-sm", c.align === "right" && "tabular text-right", c.className)}>
                  {c.cell(row)}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {pageSize && pages > 1 && (
        <div className="text-muted-foreground flex flex-wrap items-center justify-between gap-3 border-t px-3 py-2 text-xs">
          <span className="tabular">
            {t("dt.range", { from: current * pageSize + 1, to: Math.min((current + 1) * pageSize, sorted.length), total: sorted.length })}
            {total !== undefined && total > sorted.length && ` · ${t("dt.capped", { shown: sorted.length, total })}`}
          </span>
          <div className="flex items-center gap-2">
            <span className="tabular">{t("dt.page", { page: current + 1, pages })}</span>
            <Button type="button" variant="outline" size="sm" disabled={current === 0} onClick={() => setPage(current - 1)}>
              {t("dt.prev")}
            </Button>
            <Button type="button" variant="outline" size="sm" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>
              {t("dt.next")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
