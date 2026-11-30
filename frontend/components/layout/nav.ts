import {
  Bot,
  Bug,
  ClipboardCheck,
  FileSearch,
  FolderKanban,
  Frame,
  LayoutDashboard,
  ListChecks,
  PieChart,
  Settings,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
}

export const NAV_ITEMS: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/projects", label: "Projects", icon: FolderKanban },
  {
    href: "/figma-analyzer",
    label: "Figma Analyzer",
    icon: Frame,
  },
  {
    href: "/requirement-analysis",
    label: "Requirement Analysis",
    icon: FileSearch,
  },
  {
    href: "/gap-analysis",
    label: "Gap Analysis",
    icon: ClipboardCheck,
  },
  {
    href: "/test-case-generator",
    label: "Test Case Generator",
    icon: ListChecks,
  },
  {
    href: "/bug-report-generator",
    label: "Bug Report Generator",
    icon: Bug,
  },
  {
    href: "/automation",
    label: "Automation Center",
    icon: Bot,
  },
  {
    href: "/reports",
    label: "QA Reports",
    icon: PieChart,
  },
  { href: "/settings", label: "Settings", icon: Settings },
];
