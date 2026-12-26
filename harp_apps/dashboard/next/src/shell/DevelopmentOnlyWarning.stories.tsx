import type { Meta, StoryObj } from "@storybook/react-vite";
import anonymous from "../testing/fixtures/system/info/anonymous";
import { DevelopmentOnlyWarning } from "./DevelopmentOnlyWarning";
import { documentationUrl } from "./links";

const meta = {
  component: DevelopmentOnlyWarning,
  parameters: { layout: "padded" },
  args: { settings: anonymous.body.development_only_settings, documentationUrl: documentationUrl("1.2.3") },
} satisfies Meta<typeof DevelopmentOnlyWarning>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Closed: Story = {};

export const Opened: Story = {
  play: ({ canvasElement }) => canvasElement.querySelector("button")?.click(),
};
