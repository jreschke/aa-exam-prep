import { fireEvent, render, screen, waitFor, cleanup } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SourceReference } from "@/components/SourceReference";
import { PresentationAccess } from "@/components/PresentationAccess";
import { api } from "@/lib/apiClient";

vi.mock("@/lib/apiClient", () => ({
  api: { presentationUsers: vi.fn(), setPresentationAccess: vi.fn() }
}));
afterEach(cleanup);
const id = "aaaaaaaa-0000-0000-0000-aaaaaaaaaaaa";
const citation = { title: "Lecture 4", source_resource_id: id, page: 23, page_count: 95, matched: true };

it("keeps the page visible without offering an unapproved file", () => {
  const { rerender } = render(<SourceReference citation={citation} warned />);
  expect(screen.getByText("Lecture 4")).toBeVisible();
  expect(screen.getByText("PDF page 23 of 95")).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
  rerender(<SourceReference citation={{...citation, viewer: "a".repeat(64)}} warned />);
  expect(screen.getByRole("button", {name: "View source"})).toBeVisible();
});

it("does not treat a text part as a page", () => {
  render(<SourceReference citation={{ title: "Notes", locator: "Notes, part 7" }} warned={false} />);
  expect(screen.getByText(/Text part 7/)).toBeVisible();
  expect(screen.queryByText(/PDF page/)).toBeNull();
});

it("allows an administrator to grant and revoke access", async () => {
  vi.mocked(api.presentationUsers).mockResolvedValue([]);
  vi.mocked(api.setPresentationAccess).mockResolvedValue({});
  render(<PresentationAccess />);
  fireEvent.change(await screen.findByLabelText("Supabase user ID"), {target: {value: id}});
  fireEvent.click(screen.getByText("Approve"));
  fireEvent.click(await screen.findByText("Revoke"));
  await waitFor(() => expect(screen.queryByText(id)).toBeNull());
  expect(api.setPresentationAccess).toHaveBeenNthCalledWith(1,id,true);
  expect(api.setPresentationAccess).toHaveBeenNthCalledWith(2,id,false);
});
