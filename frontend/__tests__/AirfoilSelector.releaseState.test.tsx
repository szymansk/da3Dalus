/**
 * gh-1583: the selector marks airfoils that are still in work (not closed for change).
 */
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React from "react";

vi.mock("lucide-react", () => ({
  ChevronDown: (p: Record<string, unknown>) => <svg {...p} />,
  ChevronUp: (p: Record<string, unknown>) => <svg {...p} />,
  Search: (p: Record<string, unknown>) => <svg {...p} />,
  Check: (p: Record<string, unknown>) => <svg {...p} />,
}));

vi.mock("swr", () => ({
  default: vi.fn(() => ({
    data: {
      count: 3,
      airfoils: [
        { airfoil_name: "e423", content_hash: "h1", release_state: "closed" },
        { airfoil_name: "mydesign", content_hash: "h2", release_state: "in_work" },
        { airfoil_name: "clark-y", content_hash: "h3", release_state: "closed" },
      ],
    },
    error: null,
    isLoading: false,
  })),
}));

import { AirfoilSelector } from "../components/workbench/AirfoilSelector";

describe("AirfoilSelector release state (gh-1583)", () => {
  it("marks only the airfoil in work", async () => {
    const user = userEvent.setup();
    render(<AirfoilSelector label="Root" value="e423" />);
    await user.click(screen.getByRole("button"));
    const markers = screen.getAllByTestId("in-work-indicator");
    expect(markers).toHaveLength(1);
    expect(markers[0].closest("button")?.textContent).toContain("mydesign");
  });

  it("marks an airfoil in work in the in-use section too", async () => {
    const user = userEvent.setup();
    render(<AirfoilSelector label="Root" value="e423" usedNames={["mydesign", "e423"]} />);
    await user.click(screen.getByRole("button"));
    const used = screen.getAllByTestId("in-verwendung-item");
    expect(used[0].querySelector("[data-testid='in-work-indicator']")).not.toBeNull();
    expect(used[1].querySelector("[data-testid='in-work-indicator']")).toBeNull();
  });
});
