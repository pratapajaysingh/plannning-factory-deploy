import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Gate2Review } from "./Gate2Review";
import { StatusChip } from "@/components/ui/bits";

afterEach(cleanup);

function review(overrides = {}) {
  const submit = vi.fn();
  const payload = {
    markdown:
      "## Proposals awaiting client confirmation\n\n- **R5** Equal shares\n\n## Questions\n\n1. How should costs be split?",
    questions: [{ id: "C1-1", text: "How should costs be split?", why: "The policy is open." }],
    checks: [{ id: "internal", label: "Authority", passed: true }],
    issues: [],
    escalated: false,
    ...overrides,
  };
  render(<Gate2Review payload={payload} busy={false} error={null} submit={submit} />);
  return screen.getByRole("button", { name: /Approve and open/ });
}

it("renders proposed status, content and a single numbered question", () => {
  render(<StatusChip status="proposed" />);
  expect(screen.getByText("Proposed")).toBeVisible();
  expect(review()).toBeEnabled();
  expect(screen.getByText("R5")).toBeVisible();
  expect(screen.getByText("1. How should costs be split?")).toBeVisible();
  expect(screen.getByRole("heading", { name: /Proposals awaiting/ })).toBeVisible();
});

it.each([
  { issues: [{ step: 15, message: "Authority mismatch" }] },
  { checks: [] },
  { markdown: " " },
  { escalated: true },
])("blocks invalid review data", (changes) => {
  expect(review(changes)).toBeDisabled();
});

it("invalidates local approval on edits", () => {
  const approve = review();
  fireEvent.click(screen.getByText("Edit brief"));
  fireEvent.change(screen.getByLabelText("Brief text"), { target: { value: "Changed" } });
  expect(approve).toBeDisabled();
});
