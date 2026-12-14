import {
  BarChart3,
  CalendarCheck,
  Boxes,
  LayoutGrid,
  Tags,
  MessageSquareText,
  Store,
  TrendingUp,
  Users,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  key: string;
  href: string;
  icon: LucideIcon;
  /** "plan" is the guided flow; "explore" are the dashboards behind it. */
  group: "plan" | "explore";
}

/** Every customer dashboard. The API decides which of these an account's data supports. */
export const NAV: NavItem[] = [
  { key: "tab.plan", href: "/plan", icon: CalendarCheck, group: "plan" },
  { key: "tab.overview", href: "/", icon: BarChart3, group: "explore" },
  { key: "tab.forecasting", href: "/forecasting", icon: TrendingUp, group: "explore" },
  { key: "tab.inventory", href: "/inventory", icon: Boxes, group: "explore" },
  { key: "tab.comparison", href: "/comparison", icon: LayoutGrid, group: "explore" },
  { key: "tab.regional", href: "/regional", icon: Store, group: "explore" },
  { key: "tab.customers", href: "/customers", icon: Users, group: "explore" },
  { key: "tab.pricing", href: "/pricing", icon: Tags, group: "explore" },
  { key: "tab.sentiment", href: "/sentiment", icon: MessageSquareText, group: "explore" },
];

export function navForPath(pathname: string): NavItem | undefined {
  return NAV.find((n) => (n.href === "/" ? pathname === "/" : pathname.startsWith(n.href)));
}
