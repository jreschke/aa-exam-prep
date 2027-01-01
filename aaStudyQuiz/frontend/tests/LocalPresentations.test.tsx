import { fireEvent, render, screen, cleanup } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { webcrypto } from "node:crypto";
import { findLocalPdf, LocalPresentations, FolderSettings } from "@/components/LocalPresentations";

vi.mock("@/lib/useAuth", () => ({useAuth: () => ({user: {id:"test-user"}})}));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("switches local viewing on and forgets selected files when disabled", () => {
  render(<LocalPresentations><FolderSettings /></LocalPresentations>);
  const toggle = screen.getByRole("switch");
  fireEvent.click(toggle);
  fireEvent.change(screen.getByLabelText("Local course PDFs"), {target:{files:[
    new File(["pdf"],"Deck.pdf"), new File(["text"],"notes.txt")
  ]}});
  expect(screen.getByText(/1 PDF$/)).toBeVisible();
  fireEvent.click(toggle);
  fireEvent.click(toggle);
  expect(screen.getByText("Choose folder")).toBeVisible();
});

it("checks the exact revision across duplicates and skips unrelated files", async () => {
  vi.stubGlobal("crypto", webcrypto);
  const signal = new AbortController().signal;
  const sample = (name:string, text:string) =>
    ({ name, arrayBuffer: vi.fn(async () => new TextEncoder().encode(text).buffer) } as unknown as File);
  const unrelated = sample("Other.pdf","abc");
  const wrong = sample("Student_s Deck.pdf","xyz");
  const right = sample("STUDENT’S DECK.PDF","abc");
  const digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
  await expect(findLocalPdf([wrong],"Student's Deck",digest,signal)).rejects.toThrow(/differs/);
  const data = await findLocalPdf([unrelated,wrong,right],"Student's Deck",digest,signal);
  expect(new TextDecoder().decode(data)).toBe("abc");
  expect(unrelated.arrayBuffer).not.toHaveBeenCalled();
});
