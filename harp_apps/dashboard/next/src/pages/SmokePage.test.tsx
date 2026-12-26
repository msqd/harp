import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { SmokePage } from "./SmokePage";

test("renders in the lydia layout, under the product's navigation bar", () => {
  render(<SmokePage />);

  expect(within(screen.getByRole("navigation")).getByText("HARP")).toBeDefined();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Dashboard");
  expect(within(screen.getByRole("main")).getByText(/being rebuilt/)).toBeDefined();
});
