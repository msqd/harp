import type { Meta, StoryObj } from "@storybook/react-vite";
import { LiveControls } from "./TransactionsControls";

const meta = {
  component: LiveControls,
  parameters: { layout: "padded" },
  args: { onPausedChange: () => {}, onRefresh: () => {} },
} satisfies Meta<typeof LiveControls>;

export default meta;

export const Live: StoryObj<typeof meta> = { args: { paused: false } };

export const Paused: StoryObj<typeof meta> = { args: { paused: true } };
