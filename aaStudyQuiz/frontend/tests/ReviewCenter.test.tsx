import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { api, type ReviewDetail } from "@/lib/apiClient";
import { ReviewCenter } from "@/components/ReviewCenter";

vi.mock("@/lib/apiClient", () => ({
  api: { listCategories: vi.fn(), reviews: vi.fn(), reviewDetail: vi.fn(), reviewAction: vi.fn(), manualReview: vi.fn() },
}));
vi.mock("@/components/SourceReference", () => ({
  SourceReference: ({ citation }: { citation: { page: number } }) => <div>Page {citation.page}</div>,
}));

const item = { id: "sample", version: 2, review_state: "held", status: "warned", topic: "First",
  stem: "Which letter?", request: null };
const detail: ReviewDetail = {
  ...item, current_version: 2, topic_id: "first", explanation: "An explanation.",
  actions: ["verify", "correct", "categorize"], requests: [],
  options: [{ id: "a", text: "Alpha", is_correct: true }, { id: "b", text: "Beta", is_correct: false }],
  access: true, source_changed: false, passage: "A passage.", citation: { page: 20 },
  versions: [{ version: 2, captured_at: "2026-12-01", topic: "First", decision: "held", quality_score: 4,
    adjustments: 0, invalid_reason: null, invalidated_at: null }],
  review: { reasoning: "No matching evidence", reviewed_at: "2026-12-01", model_name: "reviewer",
    prompt_template_id: "test", matched: null, source_support: "insufficient", has_incorrect_answer: false,
    poorly_written: false, too_easy: false, is_administrative: false },
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.listCategories).mockResolvedValue([{ id: "second", name: "Second", parent_id: "root",
    exam_blueprint_weight: null, version: 1 }]);
  vi.mocked(api.reviews).mockResolvedValue({ items: [item], total: 1 });
  vi.mocked(api.reviewDetail).mockResolvedValue(detail);
  vi.mocked(api.reviewAction).mockResolvedValue({ state: "queued", version: 2 });
  vi.spyOn(window, "confirm").mockReturnValue(true);
});

async function openItem() {
  render(<ReviewCenter onChange={vi.fn()} />);
  fireEvent.click(await screen.findByText("Which letter?"));
  await screen.findByText("No matching evidence");
}

it("distinguishes historical missing evidence and queues only the displayed revision", async () => {
  await openItem();
  expect(screen.getByText("Page 20")).toBeInTheDocument();
  expect(screen.getByText(/Marked answer/)).toBeInTheDocument();
  expect(screen.getByText(/No excerpt was saved/)).toBeInTheDocument();
  expect(screen.getByText("A passage.")).toBeInTheDocument();
  expect(api.reviewAction).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Queue verification"));
  await waitFor(() => expect(api.reviewAction).toHaveBeenCalledWith("sample", 2, "verify", undefined));
});

it("protects evidence and suppresses duplicate requests while queued", async () => {
  vi.mocked(api.reviewDetail).mockResolvedValue({ ...detail, access: false, passage: null,
    requests: [{ action: "correct", state: "queued", version: 2, result_version: null, updated_at: "2026-12-01" }] });
  await openItem();
  expect(screen.getByText(/Presentation approval/)).toBeInTheDocument();
  expect(screen.getByText(/Queued on Mac/)).toBeInTheDocument();
  expect(screen.queryByText("Request correction")).toBeNull();
});

it("requires confirmation before moving a topic", async () => {
  await openItem();
  fireEvent.change(screen.getByLabelText("New topic"), { target: { value: "second" } });
  vi.mocked(window.confirm).mockReturnValueOnce(false);
  fireEvent.click(screen.getByText("Change topic"));
  expect(api.reviewAction).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Change topic"));
  await waitFor(() => expect(api.reviewAction).toHaveBeenCalledWith("sample", 2, "categorize", "second"));
});

it("allows human edits without asking the worker", async () => {
  vi.mocked(api.manualReview).mockResolvedValue({version:3,status:"confirmed"});
  await openItem();
  fireEvent.click(screen.getByText("Edit & verify"));
  fireEvent.change(screen.getByLabelText(/Source text for/),{target:{value:"Corrected"}});
  fireEvent.click(screen.getByLabelText("B"));
  fireEvent.change(screen.getByLabelText("Verification or correction notes"),{target:{value:"Checked"}});
  fireEvent.click(screen.getByText("Save as human verified"));
  await waitFor(() => expect(api.manualReview).toHaveBeenCalledWith("sample",expect.objectContaining({
    action:"human",version:2,source_text:"Corrected",correct:1,reason:"Checked",
  })));
  expect(api.reviewAction).not.toHaveBeenCalled();
});

it("requires a deletion reason and keeps scores by default",async () => {
  await openItem();
  fireEvent.click(screen.getByText("Delete question"));
  expect(screen.getByText("Confirm deletion")).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Reason for deletion"),{target:{value:"Duplicate"}});
  fireEvent.click(screen.getByText("Confirm deletion"));
  expect(api.manualReview).toHaveBeenCalledWith("sample",{action:"deleted",version:2,reason:"Duplicate",invalidate:false});
});

it("uses the proposed reference and preserves the original until explicit approval",async () => {
  vi.mocked(api.reviewDetail).mockResolvedValue({...detail, draft:{
    id:"draft", ready:true,stem:"New question?", explanation:"New rationale",options:detail.options,
    citation:{page:12},passage:"Page evidence",
  }});
  vi.mocked(api.manualReview).mockResolvedValue({version:3,status:"confirmed"});
  await openItem();
  expect(screen.getByText("Page 12")).toBeInTheDocument();
  expect(screen.getByDisplayValue("Page evidence")).toBeInTheDocument();
  expect(screen.getByText("Page 20")).toBeInTheDocument();
  fireEvent.change(screen.getByDisplayValue("New question?"),{target:{value:"Updated draft?"}});
  vi.mocked(window.confirm).mockReturnValueOnce(false);
  fireEvent.click(screen.getByText("Approve replacement"));
  expect(api.manualReview).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Approve replacement"));
  expect(api.manualReview).toHaveBeenCalledWith("sample",expect.objectContaining({
    draft_id:"draft",version:2,action:"human",stem:"Updated draft?",invalidate:false,
  }));
});
