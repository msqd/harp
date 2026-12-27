import type { Meta, StoryObj } from "@storybook/react-vite";
import { readFilters } from "../domain/listFilters";
import hostile from "../testing/fixtures/transactions/filters/hostile";
import recorded from "../testing/fixtures/transactions/filters/success";
import { FiltersToggle, TransactionsFilters } from "./TransactionsFilters";

const at = (address: string) => readFilters(new URLSearchParams(address));

const meta = {
  component: TransactionsFilters,
  parameters: { layout: "padded" },
  args: {
    className: "w-64",
    filters: at(""),
    facets: recorded.body,
    counted: true,
    onChange: () => {},
    onReset: () => {},
  },
} satisfies Meta<typeof TransactionsFilters>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Default: Story = {};

export const Active: Story = {
  args: {
    filters: at("endpoint=orders&status=4xx&status=5xx&flag=NULL&tag=env:staging&tpdexmin=83&tpdexmax=92&period=24h"),
  },
};

/** An endpoint gone, a method the API does not filter on, a tag value beyond those listed. */
export const UnknownValues: Story = { args: { filters: at("endpoint=gone&method=HEAD&tag=env:old") } };

export const CustomPeriod: Story = {
  args: { filters: at("from=2026-10-01T10:00:00Z&to=2026-10-01T12:37:12Z") },
};

export const RefusedDate: Story = {
  args: { filters: at("from=nope"), counted: false, failure: "Invalid 'from' datetime: expected ISO 8601, got 'nope'" },
};

/** Another search was typed: the values stay in place. */
export const Counting: Story = { args: { counted: false } };

export const Loading: Story = { args: { facets: undefined, counted: false, filters: at("method=POST") } };

export const Failed: Story = {
  args: { facets: undefined, counted: false, filters: at("method=POST"), failure: "Internal server error." },
};

/** What callers send as tags. */
export const HostileText: Story = { args: { facets: hostile.body } };

export const Toggle: Story = {
  render: () => (
    <div className="flex gap-4">
      <FiltersToggle open={false} active={0} />
      <FiltersToggle open active={3} />
    </div>
  ),
};
