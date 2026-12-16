import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it } from "vitest";

import type { Workflow } from "../types/api";
import { WorkflowPanel } from "./WorkflowPanel";

const TEXT = { title: "How this answer was made", confidence: "Routing confidence", missing: "Still missing", next: "Next steps", plan: "Multi-step plan", stopped: "Stopped early" };

const workflow: Workflow = {
  intent: "CLAIM_STATUS",
  route: "CLAIM_TOOL",
  confidence: 0.95,
  confidence_level: "HIGH",
  signals: ["matched the claim tool route", "names a specific claim, plan or case number"],
  topics: ["claim"],
  steps: [
    { step: 1, specialist: "claims", action: "Looked up claim records", status: "COMPLETED",
      tools: [{ tool_name: "get_claim_status", result_status: "SUCCEEDED", latency_ms: 12 }], evidence: 0, duration_ms: 12 },
    { step: 2, specialist: "policy", action: "Searched the plan documents and cited 1 passage(s)", status: "COMPLETED",
      tools: [], evidence: 1, duration_ms: 40 },
  ],
  evidence_status: "VERIFIED_RECORD",
  evidence_sources: 1,
  retrieval_score: 0.81,
  missing_information: ["Claim SYN-CLM-2026-000101 is waiting for more information."],
  next_steps: ["Open My claims to see the full claim record"],
  escalation_recommended: false,
  escalation_reason: null,
  duration_ms: 70,
};

describe("WorkflowPanel", () => {
  it("shows confidence in the summary and the steps when opened", async () => {
    render(<WorkflowPanel workflow={workflow} text={TEXT} />);
    expect(screen.getByText(/Routing confidence: High \(95%\)/)).toBeInTheDocument();
    await userEvent.click(screen.getByText("How this answer was made"));
    const steps = screen.getByRole("list", { name: "Workflow steps" });
    expect(steps).toHaveTextContent("Claims specialist");
    expect(steps).toHaveTextContent("Policy specialist");
    expect(screen.getByText("Claim SYN-CLM-2026-000101 is waiting for more information.")).toBeInTheDocument();
    expect(screen.getByText("Open My claims to see the full claim record")).toBeInTheDocument();
    expect(screen.getByText(/not whether the answer is correct/)).toBeInTheDocument();
  });

  it("labels a step that needs input and hides empty sections", () => {
    const asking: Workflow = { ...workflow, confidence: 0.3, confidence_level: "LOW", missing_information: [], next_steps: [],
      steps: [{ step: 1, specialist: "supervisor", action: "Asked which topic to handle first", status: "NEEDS_INPUT", tools: [], evidence: 0, duration_ms: 0 }] };
    render(<WorkflowPanel workflow={asking} text={TEXT} />);
    expect(screen.getByText(/Low \(30%\)/)).toBeInTheDocument();
    expect(screen.getByText("Needs your input")).toBeInTheDocument();
    expect(screen.queryByText("Still missing")).not.toBeInTheDocument();
  });

  it("has no accessibility violations", async () => {
    const { container } = render(<WorkflowPanel workflow={workflow} text={TEXT} />);
    const results = await axe.run(container);
    expect(results.violations).toEqual([]);
  });

  it("shows a multi-step plan with skipped steps and why it stopped", async () => {
    const planned: Workflow = {
      ...workflow,
      steps: [
        { step: 1, specialist: "claims", action: "Looked up the claim record", status: "NO_RESULT", tools: [], evidence: 0, duration_ms: 5 },
        { step: 2, specialist: "policy", action: "Explain the status (skipped)", status: "SKIPPED", tools: [], evidence: 0, duration_ms: 0 },
      ],
      plan: { name: "claim_follow_up", label: "Claim follow-up", planned_steps: 4, max_steps: 5, stopped_early: true,
        stop_reason: "No claim record to continue from" },
    };
    const { container } = render(<WorkflowPanel workflow={planned} text={TEXT} />);
    await userEvent.click(screen.getByText("How this answer was made"));
    expect(screen.getByText(/Claim follow-up/)).toBeInTheDocument();
    expect(screen.getByText("No claim record to continue from")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Workflow steps" })).toHaveTextContent("Skipped");
    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations).toEqual([]);
  });
});
