import type { Meta, StoryObj } from "@storybook/react-vite";
import failure from "../testing/fixtures/system/info/internal-error";
import success from "../testing/fixtures/system/info/success";
import { InstanceStatus } from "./InstanceStatus";

const meta = { component: InstanceStatus, parameters: { layout: "padded" } } satisfies Meta<typeof InstanceStatus>;

export default meta;

type Story = StoryObj<typeof meta>;

/** Until the API answers, the help is all there is to say. */
export const Waiting: Story = {};

export const Unreachable: Story = { args: { error: new Error(failure.body.message) } };

export const RefreshFailed: Story = { args: { ...Unreachable.args, system: success.body } };
