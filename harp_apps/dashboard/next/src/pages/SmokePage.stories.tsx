import type { Meta, StoryObj } from "@storybook/react-vite";
import { SmokePage } from "./SmokePage";

const meta = { component: SmokePage } satisfies Meta<typeof SmokePage>;

export default meta;

export const Default: StoryObj<typeof meta> = {};
