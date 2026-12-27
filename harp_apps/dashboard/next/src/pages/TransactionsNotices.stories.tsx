import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router";
import { IgnoredFilters, InProgressBanner, KeptRows, ListFailure, UpdateFailure } from "./TransactionsNotices";

const meta = {
  title: "pages/TransactionsNotices",
  parameters: { layout: "padded" },
  decorators: [
    (Story) => (
      <MemoryRouter>
        <Story />
      </MemoryRouter>
    ),
  ],
} satisfies Meta;

export default meta;

type Story = StoryObj<typeof meta>;

export const OneInProgress: Story = { render: () => <InProgressBanner count={1} /> };

export const ManyInProgress: Story = { render: () => <InProgressBanner count={1234} /> };

/** It takes no height: its place is given here. */
export const Kept: Story = {
  render: () => (
    <div className="h-10">
      <KeptRows shown />
    </div>
  ),
};

export const FailedList: Story = { render: () => <ListFailure message="Internal server error." /> };

export const FailedUpdate: Story = {
  render: () => <UpdateFailure message="The API could not be reached." since={Date.UTC(2026, 9, 1, 12, 30)} />,
};

export const RefusedFilter: Story = {
  render: () => (
    <ListFailure
      message="Invalid 'tag' filter: expected key:value, got 'env'"
      firstPage="/transactions?tag=env"
      wholeList="/transactions"
    />
  ),
};

export const Ignored: Story = {
  render: () => <IgnoredFilters written={["tpdexmin=abc", "period=2w"]} onRemove={() => {}} />,
};
