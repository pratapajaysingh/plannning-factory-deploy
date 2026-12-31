import {
  BadgeCheck, CircleAlert, CircleHelp, CircleX, Lightbulb, type LucideIcon, Medal, Search, Sparkle, UserCheck,
} from "lucide-react"; // prettier-ignore

export type Status =
  | "client_confirmed"
  | "internally_confirmed"
  | "proposed"
  | "assumed"
  | "ambiguous"
  | "missing"
  | "conflicting"
  | "market_evidence"
  | "suggested"
  | "approved_scope";

interface StatusMeta {
  label: string;
  hint: string;
  /** Crate color. */
  color: string;
  /** Chip background and text, at least 4.5:1 together. */
  bg: string;
  fg: string;
  Icon: LucideIcon;
}

// prettier-ignore
export const STATUS: Record<Status, StatusMeta> = {
  client_confirmed: { label: "Client confirmed", hint: "The client said it, and we have the quote", color: "#4CAF50", bg: "#17351F", fg: "#9BE0A8", Icon: BadgeCheck },
  internally_confirmed: { label: "PM confirmed", hint: "You said it during the grill", color: "#3F7FD0", bg: "#16304F", fg: "#A9CDF7", Icon: UserCheck },
  proposed: { label: "Proposed", hint: "Awaiting client confirmation", color: "#F2CB3A", bg: "#38300F", fg: "#F3D768", Icon: Sparkle },
  assumed: { label: "Assumed", hint: "Our guess, not in scope", color: "#F2CB3A", bg: "#38300F", fg: "#F3D768", Icon: Sparkle },
  ambiguous: { label: "Unclear", hint: "Said, but could mean several things", color: "#F08A2C", bg: "#40260E", fg: "#FFC08A", Icon: CircleAlert },
  missing: { label: "Missing", hint: "Not in the request", color: "#E8662F", bg: "#432013", fg: "#FFB59A", Icon: CircleHelp },
  conflicting: { label: "Conflict", hint: "Two items pull against each other", color: "#D64541", bg: "#451C1C", fg: "#FFB0AB", Icon: CircleX },
  market_evidence: { label: "Market evidence", hint: "Seen in research, for reference only", color: "#2AA198", bg: "#0F3733", fg: "#8FE0D6", Icon: Search },
  suggested: { label: "Suggestion", hint: "Our idea, not in scope until accepted", color: "#8E63C7", bg: "#33224A", fg: "#D6BDF5", Icon: Lightbulb },
  approved_scope: { label: "Approved scope", hint: "Approved for the build", color: "#E2B33C", bg: "#3D300C", fg: "#F7D272", Icon: Medal },
};

export const STATUS_KEYS = Object.keys(STATUS) as Status[];
